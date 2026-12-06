"""Reference analysis (built-in and with a fake Claude) and the AI mixing assistant.

No test calls the real API: FakeClient plays the model and records what it was sent.
"""
import numpy as np
import pytest
from PIL import Image, ImageDraw

from ringforge import recipe, reference
from ringforge.recipe import RecipeError

GOLD = (222, 178, 90)
WHITE_METAL = (196, 198, 202)


def ring_photo(metal=GOLD, stone=None, texture=None, seed=0):
    """A simple drawing of a ring seen from the front, on a light background."""
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", (400, 400), (245, 244, 240))
    d = ImageDraw.Draw(img)
    d.ellipse([80, 110, 320, 350], fill=metal)
    d.ellipse([112, 142, 288, 318], fill=(245, 244, 240))
    if texture == "lines":
        for x in range(80, 320, 6):
            d.line([x, 110, x, 350], fill=tuple(int(c * 0.7) for c in metal), width=2)
        d.ellipse([112, 142, 288, 318], fill=(245, 244, 240))
    elif texture == "dents":
        for _ in range(900):
            x, y = rng.uniform(80, 320), rng.uniform(110, 350)
            r = rng.uniform(2, 4)
            d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(c * rng.uniform(0.6, 1.1))
                                                                for c in metal))
        d.ellipse([112, 142, 288, 318], fill=(245, 244, 240))
    if stone == "diamond":                    # facets: bright and grey triangles
        for i in range(8):
            for j in range(5):
                col = (255, 255, 255) if (i + j) % 2 else (150, 155, 160)
                x, y = 172 + i * 7, 80 + j * 7
                d.polygon([(x, y), (x + 7, y), (x + 3, y + 7)], fill=col)
                d.polygon([(x + 7, y), (x + 7, y + 7), (x + 3, y + 7)],
                          fill=(255, 255, 255) if col[0] < 200 else (140, 145, 150))
    elif stone == "blue":
        d.ellipse([170, 70, 230, 125], fill=(30, 60, 190))
    return img


def test_gold_and_white_metal():
    gold, _ = reference.analyse_builtin(ring_photo(GOLD))
    white, _ = reference.analyse_builtin(ring_photo(WHITE_METAL))
    assert gold.metal.startswith("gold") and white.metal == "silver925"
    assert gold.stones == [] and gold.patterns == []


def test_a_sparkling_stone_on_top():
    spec, notes = reference.analyse_builtin(ring_photo(GOLD, "diamond"))
    assert len(spec.stones) == 1 and spec.stones[0].setting == "prong"
    assert 3 <= spec.stones[0].size <= 9
    assert any("clear stone" in n for n in notes)


def test_a_blue_stone_is_a_sapphire_in_a_bezel():
    spec, _ = reference.analyse_builtin(ring_photo(WHITE_METAL, "blue"))
    assert spec.stones[0].material == "sapphire" and spec.stones[0].setting == "bezel"
    assert spec.metal == "platinum950"           # white metal with a stone


def test_lines_and_dents():
    lines, _ = reference.analyse_builtin(ring_photo(GOLD, texture="lines"))
    dents, _ = reference.analyse_builtin(ring_photo(GOLD, texture="dents"))
    assert [p.kind for p in lines.patterns] == ["grooves"]
    assert [p.kind for p in dents.patterns] == ["hammered"]


def test_builtin_result_is_a_valid_recipe():
    for kw in ({}, {"stone": "diamond"}, {"stone": "blue"}, {"texture": "dents"}):
        spec, _ = reference.analyse_builtin(ring_photo(**kw))
        assert recipe.parse(recipe.to_text(spec)) is not None


# ---------------------------------------------------------------------------
# Claude path with a fake model
# ---------------------------------------------------------------------------

class Block:
    def __init__(self, text):
        self.type, self.text = "text", text


class Response:
    def __init__(self, text):
        self.content = [Block(text)]


class FakeClient:
    """Answers with the given texts in order and remembers every request."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.requests = []
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return Response(self.answers.pop(0))


GOOD = """- yellow gold, thin band
- one round stone in four prongs
```ring
ring size=13호 width=2 thickness=1.7
metal gold18k
stone size=6 material=lab_diamond setting=prong prongs=4
```"""
BAD = """```ring
ring size=13호 width=2 thickness=1.7
metal unobtainium
stone size=30 setting=prong
```"""


def test_claude_answer_is_parsed_and_checked():
    client = FakeClient(GOOD)
    spec, notes, mode = reference.analyse(ring_photo(), client=client)
    assert mode == "claude" and spec.metal == "gold18k" and spec.stones[0].prongs == 4
    req = client.requests[0]
    assert req["model"] == reference.MODEL
    assert req["messages"][0]["content"][0]["type"] == "image"
    assert "Grammar" in req["system"] and "lab_diamond" in req["system"]
    assert "try 1" in notes[-1]


def test_errors_are_sent_back_and_the_model_retries():
    client = FakeClient(BAD, GOOD)
    spec, notes, mode = reference.analyse(ring_photo(), client=client)
    assert mode == "claude" and "try 2" in notes[-1]
    retry = client.requests[1]["messages"]
    assert retry[1]["role"] == "assistant" and "unobtainium" in retry[1]["content"]
    assert "failed these checks" in retry[2]["content"]


def test_after_three_bad_answers_the_builtin_analysis_is_used():
    client = FakeClient(BAD, BAD, BAD)
    spec, notes, mode = reference.analyse(ring_photo(), client=client)
    assert mode == "built-in" and len(client.requests) == 3
    assert "did not pass" in notes[0]


def test_network_errors_fall_back_too():
    class Broken:
        class messages:
            @staticmethod
            def create(**kw):
                raise ConnectionError("offline")
    spec, notes, mode = reference.analyse(ring_photo(), client=Broken())
    assert mode == "built-in" and "ConnectionError" in notes[0]


def test_no_key_means_builtin(monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    spec, notes, mode = reference.analyse(ring_photo())
    assert mode == "built-in"


def test_where_the_key_comes_from(monkeypatch, tmp_path):
    monkeypatch.setattr(reference, "dotenv_paths", lambda: [str(tmp_path / ".env")])
    assert reference.find_key("") == (None, None)
    (tmp_path / ".env").write_text('ANTHROPIC_API_KEY="sk-test-env-file"\n')
    assert reference.find_key("") == ("sk-test-env-file", ".env file")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-variable")
    assert reference.find_key("")[1] == "ANTHROPIC_API_KEY"
    assert reference.find_key("  sk-test-typed ") == ("sk-test-typed", "typed in the app")


def test_ai_mix_and_change_view():
    a = recipe.parse("ring size=13호 width=2 thickness=1.7\nmetal gold18k\n"
                     "stone size=6 material=lab_diamond setting=prong prongs=4")
    b = recipe.parse("ring size=13호 width=4 thickness=1.8\nmetal silver925\npattern hammered")
    answer = """- stone from A, hammered band from B, gold from A
```ring
ring size=13호 width=4 thickness=1.8
metal gold18k
stone size=6 material=lab_diamond setting=prong prongs=4
pattern hammered
```"""
    client = FakeClient(answer)
    spec, why, attempts = reference.mix_with_claude(client, recipe.to_text(a), recipe.to_text(b),
                                                    "A's stone on B's band")
    assert attempts == 1 and "stone from A" in why
    assert "A's stone on B's band" in client.requests[0]["messages"][0]["content"][0]["text"]
    src = dict((line.split()[0], s) for s, line in reference.changes(spec, a, b))
    assert src["metal"] == "A" and src["stone"] == "A" and src["ring"] == "B"
    assert src["pattern"] in ("B", "new")


# ---------------------------------------------------------------------------
# The app's Mix designs tab (plain functions, fake model)
# ---------------------------------------------------------------------------

def test_app_analyses_photos_and_mixes(monkeypatch, tmp_path):
    import app
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    a, b, notes = app.analyse_photos(ring_photo(stone="diamond"), None, "", "old A", "old B")
    assert "built-in" in a and b == "old B" and "Photo A" in notes
    a, b, notes = app.analyse_photos(ring_photo(), ring_photo(), "", "", "",
                                     client=FakeClient(GOOD, GOOD))
    assert "(claude)" in a and "(claude)" in b
    # AI mix without a key: a clear message, no crash
    pics, msg, texts, chosen = app.ai_mix(a, b, "anything", "")
    assert pics == [] and "needs an API key" in msg
    pics, msg, texts, chosen = app.ai_mix(a, b, "same ring", "", ring_photo(), None,
                                          client=FakeClient(GOOD))
    assert chosen == texts[0]
    assert len(pics) == 1 and "| from | recipe line |" in msg and texts
    assert "sk-" not in msg


def test_key_status_never_shows_the_key(monkeypatch, tmp_path):
    import app
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    assert "built-in" in app.key_status("")
    status = app.key_status("sk-ant-secret-123")
    assert "Claude" in status and "secret" not in status


def test_answers_that_break_a_design_rule_are_sent_back():
    two_heads = """```ring
ring size=13호 width=2.5 thickness=1.8
metal gold14k
stone size=6 material=lab_diamond setting=prong
stone size=6 material=lab_diamond setting=prong angle=5
```"""
    client = FakeClient(two_heads, GOOD)
    spec, notes, mode = reference.analyse(ring_photo(), client=client)
    assert mode == "claude" and "try 2" in notes[-1]
    assert "too close" in client.requests[1]["messages"][2]["content"]


def test_api_errors_are_described_without_the_key():
    class NotFound(Exception):
        status_code = 404
    NotFound.__module__ = "anthropic._exceptions"
    text = reference.describe_error(NotFound("sk-ant-secret"))
    assert "404" in text and "model" in text and "secret" not in text
    assert "unexpected" in reference.describe_error(TypeError("x"))


def test_a_rose_gold_band_is_not_a_ruby():
    spec, _ = reference.analyse_builtin(ring_photo((205, 95, 80)))
    assert spec.stones == []


# ---------------------------------------------------------------------------
# Gemini adapter (fake HTTP, never the network)
# ---------------------------------------------------------------------------

class FakeHTTP:
    """Stands in for urllib's urlopen: records the request, answers with Gemini JSON."""

    def __init__(self, *answers, status=None):
        self.answers, self.status, self.requests = list(answers), status, []

    def __call__(self, req, timeout=None):
        import io
        import json
        import urllib.error
        self.requests.append(req)
        if self.status:
            raise urllib.error.HTTPError(req.full_url, self.status, "Too Many Requests", {}, None)
        body = {"candidates": [{"content": {"parts": [{"text": self.answers.pop(0)}]}}]}

        class R(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return R(json.dumps(body).encode())


def test_gemini_keys_are_recognised():
    assert reference.provider("AIzaSyFakeKey") == "gemini"
    assert reference.provider("sk-ant-fake") == "claude"


def test_gemini_adapter_translates_the_request_and_the_answer():
    import json
    http = FakeHTTP(BAD, GOOD)
    client = reference.GeminiClient("AIza-test-key", urlopen=http)
    spec, notes, mode = reference.analyse(ring_photo(), client=client)
    assert mode == "claude" and spec.metal == "gold18k" and "Gemini" in notes[-1]
    first = json.loads(http.requests[0].data)
    assert "Grammar" in first["system_instruction"]["parts"][0]["text"]
    assert first["contents"][0]["parts"][0]["inline_data"]["mime_type"] == "image/jpeg"
    assert http.requests[0].get_header("X-goog-api-key") == "AIza-test-key"
    assert "gemini-2.5-flash" in http.requests[0].full_url
    retry = json.loads(http.requests[1].data)["contents"]
    assert [c["role"] for c in retry] == ["user", "model", "user"]


def test_gemini_free_limit_message():
    client = reference.GeminiClient("AIza-test-key", urlopen=FakeHTTP(status=429))
    spec, notes, mode = reference.analyse(ring_photo(), client=client)
    assert mode == "built-in" and "free daily limit" in notes[0]


def test_ai_mix_sends_both_photos():
    client = FakeClient(GOOD)
    reference.mix_with_claude(client, "a", "b", "leaves of A", images=(ring_photo(), ring_photo()))
    content = client.requests[0]["messages"][0]["content"]
    assert [c["type"] for c in content][:4] == ["text", "image", "text", "image"]
    assert "Not possible" in client.requests[0]["system"]


def test_an_unclosed_code_block_with_bullets_still_works():
    # what Gemini really answered on Dec 6: bullets with '=', then a ```ring block never closed
    answer = ("- metal = silver\n- stone: green\n- Not possible: moons\n\n```ring\n"
              "ring size=13호 width=3 thickness=1.9\nmetal silver925\n"
              "stone size=9 material=tourmaline setting=prong prongs=4 cut=emerald ratio=2\n"
              "pattern vines leaves=12")
    spec, notes, mode = reference.analyse(ring_photo(), client=FakeClient(answer))
    assert mode == "claude" and spec.stones[0].cut == "emerald" and "try 1" in notes[-1]
