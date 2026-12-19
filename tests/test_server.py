"""The page's server: who may call it, how much it does at once, what it reports of a build, and what its helpers refuse."""
import http.client, json, re, threading, time
from http.server import ThreadingHTTPServer
from unittest import mock

import pytest
from hypothesis import given, settings, strategies as st

from townread import outreach, server, sites

JSON = {"Content-Type": "application/json"}
ASK = json.dumps({"market": "no-such-market", "question": "What do reviewers say about prices?"}).encode()
BUILD = json.dumps({"request": "dentists in Testville"}).encode()
names = st.from_regex(r"[a-z0-9]([a-z0-9.-]{0,30}[a-z0-9])?", fullmatch=True).filter(lambda h: h not in server.HOSTS)
ports = st.one_of(st.just(""), st.integers(1, 65535).map(lambda p: f":{p}"))


@pytest.fixture(scope="module")
def port():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd.server_address[1]
    httpd.shutdown()


def call(port, method, path, headers, body=b""):
    """One request with exactly these headers. `Host` is ours unless given."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.putrequest(method, path, skip_host=True)
    for k, v in ({"Host": f"127.0.0.1:{port}"} | headers).items():
        c.putheader(k, v)
    if method == "POST":
        c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse()
    out = r.status, r.read()
    c.close()
    return out


def nothing_started():
    with server.LOCK:
        return not server.ASKING and not server.BUILDING


def test_the_page_itself_is_served(port):
    assert call(port, "GET", "/", {})[0] == 200
    assert call(port, "GET", "/", {"Host": "localhost"})[0] == 200
    assert call(port, "GET", "/app.js", {"Sec-Fetch-Site": "same-origin"})[0] == 200


@pytest.mark.parametrize("path, kind", [("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css"), ("/api/nothing", "application/json")])
def test_every_reply_says_what_it_is_and_stays_out_of_frames(port, path, kind):
    # The browser is told not to guess a type, so the page's files must name theirs whatever this machine's table of types says.
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    with mock.patch.object(server.mimetypes, "guess_type", lambda name: ("text/plain", None)):
        c.request("GET", path)
        r = c.getresponse()
        r.read()
    assert r.getheader("Content-Type").split(";")[0] == kind
    assert r.getheader("X-Content-Type-Options") == "nosniff" and r.getheader("X-Frame-Options") == "DENY"
    c.close()


def test_a_public_copy_builds_no_market_even_when_asked_to(port):
    with mock.patch.object(server, "NEW_MARKETS", True), mock.patch.object(server, "ANONYMOUS", True):
        assert call(port, "POST", "/api/market", JSON, BUILD)[0] == 403
    assert nothing_started()


@settings(max_examples=60, deadline=None)
@given(names, ports, st.sampled_from(["/", "/app.js", "/api/markets", "/api/reviews?market=manila&ids=C001-R01"]))
def test_a_name_that_is_not_this_servers_is_refused(port, name, at, path):
    # Another site's domain pointed at 127.0.0.1 reaches the server under that site's name: answering would let its script read everything.
    assert call(port, "GET", path, {"Host": name + at})[0] == 403
    assert call(port, "POST", "/api/ask", {"Host": name + at} | JSON, ASK)[0] == 403
    assert nothing_started()


elsewhere = st.one_of(st.just({"Origin": "null"}), st.sampled_from(["cross-site", "same-site"]).map(lambda s: {"Sec-Fetch-Site": s}),
                      st.tuples(st.sampled_from(["http", "https"]), names, ports).map(lambda o: {"Origin": f"{o[0]}://{o[1]}{o[2]}"}))


@settings(max_examples=60, deadline=None)
@given(elsewhere)
def test_another_sites_page_cannot_call_the_api(port, sent):
    # Each of these would spend the runner's credit: a translation, a question, a new market.
    with mock.patch.object(server, "NEW_MARKETS", True):
        assert call(port, "GET", "/api/english?market=manila&id=C001-R01", sent)[0] == 403
        assert call(port, "GET", "/api/markets", sent)[0] == 403
        assert call(port, "POST", "/api/ask", sent | JSON, ASK)[0] == 403
        assert call(port, "POST", "/api/market", sent | JSON, BUILD)[0] == 403
    assert nothing_started()


@settings(max_examples=40, deadline=None)
@given(st.one_of(st.none(), st.sampled_from(["text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x", "text/json", "application/jsonp"])),
       st.sampled_from(["/api/ask", "/api/market"]))
def test_a_post_a_form_could_send_is_refused(port, ctype, path):
    # A form, or a script on another site, can post without the browser asking first only with these content types.
    with mock.patch.object(server, "NEW_MARKETS", True):
        assert call(port, "POST", path, {"Content-Type": ctype} if ctype else {}, ASK if path == "/api/ask" else BUILD)[0] == 403
    assert nothing_started()


@settings(max_examples=40, deadline=None)
@given(st.one_of(st.just(b"["), st.just(b"{\"market\": "), st.just(b"\xff\xfe"), st.just(b" " * (server.MAX_BODY + 1)),
                 st.recursive(st.none() | st.booleans() | st.integers() | st.text(max_size=20), lambda x: st.lists(x, max_size=3), max_leaves=6).map(lambda v: json.dumps(v).encode())),
       st.sampled_from(["/api/ask", "/api/market"]))
def test_a_body_that_is_not_a_small_json_object_is_refused(port, body, path):
    with mock.patch.object(server, "NEW_MARKETS", True):
        assert call(port, "POST", path, JSON, body)[0] == 400
    assert nothing_started()


def held():
    """Stand-ins for the work a question or a build does, which wait until released and spend nothing."""
    release = threading.Event()
    wait = lambda *a, **k: release.wait(10) and ("held", {"questions": []})
    return release, [mock.patch.object(server, "ask", wait), mock.patch.object(server, "first_take", wait), mock.patch.object(server, "index_of", lambda m: {}),
                     mock.patch.object(server, "keys_for", lambda m: (1, 2)), mock.patch("townread.newmarket.create", wait)]


def settle():
    for _ in range(200):
        if nothing_started():
            return
        time.sleep(0.01)
    raise AssertionError("work was still under way")


@settings(max_examples=25, deadline=None)
@given(st.integers(0, 3 * server.MAX_ASKING))
def test_no_more_questions_are_answered_at_once_than_the_limit(n):
    release, stand_ins = held()
    try:
        for s in stand_ins:
            s.start()
        ids = [server.start("held", f"What do reviewers say about thing {i}?", limit=True) for i in range(n)]
        assert sum(i is not None for i in ids) == min(n, server.MAX_ASKING)
        with server.LOCK:
            assert len(server.ASKING) == min(n, server.MAX_ASKING)
        for i in filter(None, ids):  # a question already under way is not refused: asking again gives its id
            assert server.start("held", next(a["question"] for (_, k), a in server.ASKING.items() if k == i), limit=True) == i
    finally:
        release.set()
        settle()
        for s in stand_ins:
            s.stop()


def test_one_market_is_built_at_a_time():
    release, stand_ins = held()
    try:
        for s in stand_ins:
            s.start()
        first = server.build("dentists in Testville")
        assert first and server.build("florists in Testville") is None and server.build("dentists in Testville") is None
        with server.LOCK:
            assert list(server.BUILDING) == [first]
    finally:
        release.set()
        settle()
        for s in stand_ins:
            s.stop()


steps = st.lists(st.tuples(st.sampled_from(["Plan the search", "Find the businesses", "Collect the reviews", "Build the prompt"]),
                           st.sampled_from(["Savant", "Nimble", "Code"]), st.text(max_size=20)), max_size=30)


@given(steps)
def test_a_builds_log_has_each_step_once_in_order_with_its_latest_detail(told):
    job = {"log": [], "step": None}
    note = server.logger(job)
    for name, tool, detail in told:
        note(name, tool, detail)
    runs = [t for n, t in enumerate(told) if n == 0 or t[0] != told[n - 1][0]]
    assert [s["name"] for s in job["log"]] == [name for name, _, _ in runs]
    details, n = [], -1
    for name, _, detail in told:  # the detail a step ends with is the last one it was told
        if not details or name != told[n][0]:
            details.append(detail)
        else:
            details[-1] = detail
        n += 1
    assert [s["detail"] for s in job["log"]] == details
    assert all(s["ended"] is not None and s["started"] <= s["ended"] for s in job["log"][:-1])  # only the last step is still going
    assert all(a["ended"] <= b["started"] for a, b in zip(job["log"], job["log"][1:]))
    if told:
        assert job["log"][-1]["ended"] is None and job["step"] == told[-1][0]


@given(st.ip_addresses(), st.sampled_from(["http", "https"]), st.sampled_from(["", "/", "/about", ":8080/admin"]))
def test_a_website_on_this_machine_or_its_network_is_never_fetched(ip, scheme, rest):
    # A listing's website is whatever its owner typed: 127.0.0.1, 10.x, 192.168.x, a cloud's 169.254.169.254.
    url = f"{scheme}://{f'[{ip}]' if ip.version == 6 else ip}{rest}"
    if not ip.is_global:
        assert not sites.public(url)
        assert sites.fetch(url) == ("", url)


@given(st.sampled_from(["file", "ftp", "gopher", "data", "javascript", ""]), st.text(max_size=30))
def test_only_web_addresses_are_fetched(scheme, rest):
    assert not sites.public(f"{scheme}://{rest}" if scheme else rest)


@given(st.one_of(st.text(), st.tuples(st.sampled_from(["=", "+", "-", "@", "\t", "\r"]), st.text()).map("".join), st.integers(), st.none()))
def test_no_cell_opens_in_a_spreadsheet_as_a_formula(value):
    cell = outreach.plain(value)
    if not isinstance(value, str):
        assert cell == value
    else:
        assert cell in (value, "'" + value)
        assert cell[:1] not in ("=", "@", "\t", "\r")
        assert cell[:1] not in ("+", "-") or re.fullmatch(r"[+-][\d ().-]+", cell)  # a phone number stays as it is


listing = st.fixed_dictionaries({"cid": st.from_regex(r"C\d{3}", fullmatch=True), "name": st.text(max_size=12), "city": st.text(max_size=12), "read": st.integers(0, 60),
                                 "rating": st.none() | st.floats(1, 5), "reviews_total": st.none() | st.integers(0, 9000)}, optional={"area": st.none() | st.text(max_size=12)})
review = st.fixed_dictionaries({"cid": st.from_regex(r"C\d{3}", fullmatch=True), "rating": st.integers(1, 5), "text": st.text(max_size=30)})


@given(st.one_of(listing, st.fixed_dictionaries({"findings": st.just([]), "list": st.lists(listing, max_size=6)}), st.dictionaries(st.from_regex(r"C\d{3}-R\d{2}", fullmatch=True), review, max_size=4),
                 st.lists(st.integers(), max_size=3)))
def test_a_public_copy_never_serves_what_singles_out_a_listing(body):
    # A city, a rating and a count of reviews together match one place on Google Maps.
    before = json.loads(json.dumps(body))
    after = server.unlisted(body)
    shown = [after] + after.get("list", []) if isinstance(after, dict) else []
    assert all(b.get(k) is None for b in shown if isinstance(b, dict) and "cid" in b and "read" in b for k in ("area", "rating", "reviews_total"))
    if isinstance(before, dict) and "read" not in before and "list" not in before:
        assert after == before  # reviews keep their own stars



@pytest.mark.parametrize("piece", ["<script>", "<a ", "<style", "<a href=", "<p", "<!--", "</div", "<a href='x"])
def test_a_page_built_to_stall_the_reader_is_read_in_one_pass(piece):
    # Each unclosed tag used to make the rest of the page be searched again: 100,000 bytes took 5 to 47 seconds, four times more per doubling.
    page = piece * (sites.LIMIT // len(piece))  # as large as a page is read
    began = time.time()
    sites.sentences(page)
    sites.links(page, "https://example.com/")
    assert time.time() - began < 3
