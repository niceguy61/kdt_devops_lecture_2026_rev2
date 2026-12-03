"""lesson-NN.md → 슬라이드 목록(dict). slides.yaml의 교시별 본문을 md에서 만들어 붙인다.

사용: python3 build/md2slides.py src/week5/day3 /tmp/_s.json   (slides.yaml은 손 슬라이드 원본 그대로 둔다)
규칙
- 각 교시: 기존 section 슬라이드 + md에서 만든 본문 + 기존 손 슬라이드 중 그림류(image·cards·statement·steps·compare) + md의 확인 문제
- 문단 → bullets, 코드 → code(바로 뒤 결과 블록 · check 상자를 out으로), 표 → table, 그림 → image, 상자 → note
- 발표자 노트에 원문 문단을 그대로 넣어 강사가 50분을 끌고 갈 수 있게 한다
"""
import re, sys, os, glob, copy
import yaml

KEEP_TYPES = {"image", "cards", "statement", "steps", "compare"}
NOTE_KINDS = {"key", "myth", "academic", "trend", "tip", "warn", "example", "analogy", "trouble", "term", "lab", "cleanup"}
OUT_LANGS = {"text", "output", "console", ""}


def clean(t):
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = t.replace("`", "")
    t = re.sub(r"(?<!\*)\*(?!\*)([^*\n]+)(?<!\*)\*(?!\*)", r"\1", t)  # *기울임* → 평문
    t = re.sub(r"<(https?://[^>]+)>", r"\1", t)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"[ \t]+", " ", t).strip()


def plain(t):
    return clean(t).replace("**", "")


def dedent(lines, n=4):
    return [l[n:] if l.startswith(" " * n) else l.lstrip() if not l.strip() else l for l in lines]


def parse(lines):
    """블록 목록: (kind, data)"""
    out, i = [], 0
    while i < len(lines):
        l = lines[i]
        if not l.strip():
            i += 1; continue
        m = re.match(r"^(#{1,4}) (.*)", l)
        if m:
            out.append(("h%d" % len(m.group(1)), m.group(2).strip())); i += 1; continue
        m = re.match(r"^```(\S*)", l)
        if m:
            lang, j, body = m.group(1), i + 1, []
            while j < len(lines) and not lines[j].startswith("```"):
                body.append(lines[j]); j += 1
            out.append(("code", (lang, "\n".join(body)))); i = j + 1; continue
        m = re.match(r'^(!!!|\?\?\?\+?) (\w+)(?: "(.*)")?', l)
        if m:
            kind, title, j, body = m.group(2), m.group(3) or "", i + 1, []
            while j < len(lines) and (lines[j].startswith("    ") or not lines[j].strip()):
                body.append(lines[j]); j += 1
            while body and not body[-1].strip():
                body.pop()
            out.append(("adm", (kind, title, parse(dedent(body))))); i = j; continue
        m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", l)
        if m:
            out.append(("img", (m.group(1), m.group(2)))); i += 1; continue
        if l.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in re.split(r"(?<!\\)\|", lines[i].strip().strip("|"))]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append([c.replace("\\|", "|") for c in cells])
                i += 1
            out.append(("table", rows)); continue
        if re.match(r"^\s*([-*]|\d+\.) ", l):
            items = []
            while i < len(lines) and lines[i].strip() and (re.match(r"^\s*([-*]|\d+\.) ", lines[i]) or lines[i].startswith("  ")):
                if re.match(r"^\s*([-*]|\d+\.) ", lines[i]):
                    ind = len(lines[i]) - len(lines[i].lstrip())
                    items.append(("  - " if ind >= 2 else "") + re.sub(r"^\s*([-*]|\d+\.) ", "", lines[i]))
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            out.append(("list", items)); continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#|```|!!!|\?\?\?|\||!\[|\s*([-*]|\d+\.) )", lines[i]):
            para.append(lines[i].strip()); i += 1
        if para:
            out.append(("p", " ".join(para)))
        else:
            i += 1
    return out


def split_sentences(t):
    s = re.split(r"(?<=[다요까죠])\. (?=\S)|(?<=[.?!])\s+(?=[A-Z가-힣\"(])", t)
    return [x.strip() for x in s if x.strip()]


def text_items(blocks):
    """p · list 블록을 글머리 항목으로"""
    items = []
    for k, d in blocks:
        if k == "p":
            t = clean(d)
            if len(t) > 170:
                sents, cur = split_sentences(t), ""
                for s_ in sents:
                    s_ = s_ if s_.endswith((".", "?", "!", ":", ")")) else s_ + "."
                    if cur and len(cur) + len(s_) > 150:
                        items.append(cur); cur = s_
                    else:
                        cur = (cur + " " + s_).strip()
                if cur:
                    items.append(cur)
            elif t:
                items.append(t)
        elif k == "list":
            items += [("  - " + clean(x[4:])) if x.startswith("  - ") else clean(x) for x in d]
    return items


def chunk_items(items, maxlen=560, maxn=6):
    out, cur, n = [], [], 0
    for it in items:
        if cur and (n + len(it) > maxlen or len(cur) >= maxn):
            out.append(cur); cur, n = [], 0
        cur.append(it); n += len(it)
    if cur:
        out.append(cur)
    return out


def code_chunks(code, maxl=16):
    lines = code.rstrip("\n").split("\n")
    if len(lines) <= maxl + 4:
        return [code.rstrip("\n")]
    res, cur = [], []
    for l in lines:
        cur.append(l)
        if len(cur) >= maxl and (not l.strip() or len(cur) >= maxl + 6):
            res.append("\n".join(cur).strip("\n")); cur = []
    if cur:
        if len(cur) < 5 and res:
            res[-1] += "\n" + "\n".join(cur)
        else:
            res.append("\n".join(cur).strip("\n"))
    return [r for r in res if r.strip()]


def table_slide(title, rows, notes=""):
    head, body = [plain(c) for c in rows[0]], [[plain(c) for c in r] for r in rows[1:]]
    n = len(head)
    body = [(r + [""] * n)[:n] for r in body]
    mx = [max([len(head[j])] + [len(r[j]) for r in body]) for j in range(n)]
    mx = [min(max(9, m), 60) for m in mx]
    tot = sum(mx)
    colw = [round(12.133 * m / tot, 2) for m in mx]
    colw[-1] = round(12.133 - sum(colw[:-1]), 2)
    slides = []
    for k in range(0, max(1, len(body)), 8):
        part = body[k:k + 8]
        if not part:
            continue
        slides.append({"type": "table", "title": title + (" (계속)" if k else ""), "head": head, "rows": part, "colw": colw, "notes": notes})
    return slides


def lesson_slides(md_path):
    lines = open(md_path, encoding="utf-8").read().split("\n")
    blocks = parse(lines)
    slides, quiz, title, pend = [], None, "", []
    used_imgs = set()

    def flush(t=None):
        nonlocal pend
        its = text_items(pend)
        if its:
            ch = chunk_items(its)
            for k, c in enumerate(ch):
                slides.append({"type": "bullets", "title": (t or title) + (" (계속)" if k else ""), "items": c,
                               "notes": "\n".join(x.replace("**", "") for x in c)})
        pend = []

    i = 0
    skip = False
    while i < len(blocks):
        k, d = blocks[i]
        if k == "h1":
            i += 1; continue
        if k in ("h2", "h3"):
            flush()
            ht = plain(d)
            skip = ht.startswith("참고 문헌") or ht.startswith("참고 자료")
            title = ht if k == "h2" or not title else ht
            i += 1; continue
        if skip:
            i += 1; continue
        if k in ("p", "list"):
            pend.append((k, d)); i += 1; continue
        if k == "img":
            flush()
            alt, src = d
            m = re.search(r"assets/(.+)$", src)
            if m:
                used_imgs.add(os.path.basename(m.group(1)))
                slides.append({"type": "image", "title": title, "img": m.group(1), "callout": plain(alt) if alt else None})
            i += 1; continue
        if k == "table":
            intro = text_items(pend)
            notes = "\n".join(intro)
            short = intro and len(notes) < 110 and len(d) <= 5
            if short:
                pend = []
            else:
                flush()
            if len(d) >= 2:
                ts = table_slide(title, d, notes)
                if short:
                    ts[0]["callout"] = notes.replace("**", "")
                slides += ts
            i += 1; continue
        if k == "code":
            lang, code = d
            intro = text_items(pend)
            if intro and len(" ".join(intro)) < 120:
                pend = []          # 짧은 안내는 코드 슬라이드 아래 한 줄로
            else:
                flush()
            out = None
            j = i + 1
            if j < len(blocks):
                nk, nd = blocks[j]
                if nk == "code" and nd[0] in OUT_LANGS and lang not in OUT_LANGS:
                    out = nd[1]; i = j
                elif nk == "adm" and nd[0] == "check" and nd[2] and all(b[0] == "code" for b in nd[2]):
                    out = "\n".join(b[1][1] for b in nd[2]); i = j
            shell = {"bash": "bash", "sh": "bash", "powershell": "PowerShell", "ps1": "PowerShell", "yaml": "YAML", "hcl": "HCL (Terraform)",
                     "python": "Python", "json": "JSON", "dockerfile": "Dockerfile", "sql": "SQL", "text": "결과", "ini": "설정", "toml": "설정"}.get(lang.lower(), lang or "터미널")
            chunks = code_chunks(code)
            for n_, c in enumerate(chunks):
                sl = {"type": "code", "title": title + (f" ({n_ + 1}/{len(chunks)})" if len(chunks) > 1 else ""), "shell": shell, "code": c}
                if out and n_ == len(chunks) - 1 and len(out.split("\n")) + len(c.split("\n")) <= 34:
                    sl["out"] = out
                if intro and n_ == 0 and len(" ".join(intro)) < 120:
                    sl["callout"] = " ".join(intro).replace("**", "")
                sl["notes"] = "\n".join(x.replace("**", "") for x in intro)
                slides.append(sl)
            if out and "out" not in slides[-1]:
                slides.append({"type": "code", "title": title + " — 결과", "shell": "결과", "code": out.rstrip("\n")})
            i += 1; continue
        if k == "adm":
            kind, atitle, body = d
            flush()
            if kind == "quiz":
                qs, ans = [], []
                for bk, bd in body:
                    if bk == "list":
                        qs += [plain(x) for x in bd]
                    elif bk == "adm" and bd[0] == "answer":
                        for ak, ad in bd[2]:
                            if ak == "list":
                                ans += [plain(x) for x in ad]
                if qs:
                    quiz = {"type": "quiz", "title": "확인 문제", "questions": qs[:6],
                            "answers": "  ".join(f"{n + 1}) {a}" for n, a in enumerate(ans))}
            elif kind in ("goal", "diary", "answer"):
                pass
            elif kind == "check":
                codes = [b for b in body if b[0] == "code"]
                its = text_items([b for b in body if b[0] in ("p", "list")])
                if codes and slides and slides[-1]["type"] == "code" and "out" not in slides[-1]:
                    slides[-1]["out"] = "\n".join(c[1][1] for c in codes)
                    if its:
                        slides[-1].setdefault("callout", its[0].replace("**", "")[:110])
                elif codes:
                    slides.append({"type": "code", "title": (plain(atitle) or "확인") + " — " + title, "shell": "결과", "code": "\n".join(c[1][1] for c in codes), "notes": "\n".join(its)})
                if its and not codes:
                    slides.append({"type": "note", "kind": "check", "kicker": "확인", "title": plain(atitle) or (title + " — 확인"), "body": its, "notes": "\n".join(its)})
            else:
                its = text_items([b for b in body if b[0] in ("p", "list")])
                tables = [b for b in body if b[0] == "table"]
                codes = [b for b in body if b[0] == "code"]
                head = plain(atitle) or title
                if its:
                    for n_, c in enumerate(chunk_items(its, maxlen=620, maxn=7)):
                        slides.append({"type": "note", "kind": kind if kind in NOTE_KINDS else "key", "title": head + (" (계속)" if n_ else ""),
                                       "body": c, "notes": "\n".join(x.replace("**", "") for x in c)})
                for tb in tables:
                    slides += table_slide(head, tb[1])
                for cb in codes:
                    for c in code_chunks(cb[1][1]):
                        slides.append({"type": "code", "title": head, "shell": cb[1][0] or "bash", "code": c})
            i += 1; continue
        i += 1
    flush()
    return slides, quiz, used_imgs


def rebuild(day_dir, out_json):
    spec = yaml.safe_load(open(os.path.join(day_dir, "slides.yaml"), encoding="utf-8"))
    old = spec["slides"]
    head, lessons, tail, cur = [], [], [], None
    for s_ in old:
        if s_["type"] == "section":
            cur = {"section": s_, "rest": []}; lessons.append(cur)
        elif s_["type"] == "summary":
            tail.append(s_); cur = None
        elif cur is None and not lessons:
            head.append(s_)
        elif cur is None:
            tail.append(s_)
        else:
            cur["rest"].append(s_)
    new = list(head)
    mds = sorted(glob.glob(os.path.join(day_dir, "lesson-*.md")))
    for n, les in enumerate(lessons):
        new.append(les["section"])
        if n >= len(mds):
            new += les["rest"]; continue
        body, quiz, used = lesson_slides(mds[n])
        keep = []
        for s_ in les["rest"]:
            if s_["type"] not in KEEP_TYPES:
                continue
            if s_["type"] == "image" and os.path.basename(s_.get("img", "")) in used:
                continue
            if s_["type"] == "compare" and re.search(r"학술|트렌드", s_.get("title", "")):
                continue
            keep.append(s_)
        old_quiz = [s_ for s_ in les["rest"] if s_["type"] == "quiz"]
        new += body + keep + ([quiz] if quiz else old_quiz)
    new += tail
    spec["slides"] = new
    for s_ in new:
        for k in [k for k, v in s_.items() if v is None or v == ""]:
            del s_[k]
    import json
    json.dump(spec, open(out_json, "w", encoding="utf-8"), ensure_ascii=False)
    return len(new)


if __name__ == "__main__":
    print(sys.argv[1], "slides:", rebuild(sys.argv[1].rstrip("/"), sys.argv[2]))
