#!/usr/bin/env python3
"""wikiend 검사. 읽기만 하고 파일을 바꾸지 않는다.

  check.py diff  <백업> <지금 폴더> [--trash <뺀 파일 폴더>] [--raw-dir raw] [--exact]
  check.py links <볼트나 저장소> <위키 상대 경로> [--backup <백업>] [--trash <뺀 파일 폴더>] [--from <옮기기 전 상대 경로>]   (위키가 곧 저장소면 ".")
  check.py lost  <위키 폴더> <뺄 페이지>... [--pages-dir wiki]   (빼기 전, 위키 폴더 기준 상대 경로)
  check.py lost  <위키 폴더> --backup <백업> [--pages-dir wiki]   (정리한 뒤, 줄여 쓴 페이지까지)

끝난 값: 0 문제 없음, 1 확인할 것 있음, 2 잘못 불렀거나 읽지 못해 멈춤
"""
import argparse, hashlib, json, os, re, sys
from pathlib import Path
from unicodedata import normalize
from urllib.parse import unquote

SKIP = {".git", ".obsidian", ".trash", "node_modules", "__pycache__", ".ruff_cache", ".venv", "venv"}
nfc = lambda s: normalize("NFC", str(s))


def die(msg):
    print(msg)
    sys.exit(2)


def unreadable(e):
    die(f"읽지 못해 멈춤: {e.filename} ({e.strerror})")


def files(root, skip=frozenset({".git"}), without=(), onerror=None):
    """{상대 경로(NFC): 실제 경로}. without: 빼고 볼 폴더의 실제 경로"""
    out, without = {}, {os.path.realpath(x) for x in without if x}

    def cache(d, x):   # graft는 이름만 같은 보통 폴더일 수 있어 안을 본다
        return x in skip or (skip is SKIP and x == "graft" and any(os.path.exists(os.path.join(d, x, y)) for y in (".graph", ".cache", "INDEX.md")))
    for d, dirs, names in os.walk(root, onerror=onerror):
        links = [x for x in dirs if os.path.islink(os.path.join(d, x))]
        dirs[:] = [x for x in dirs if x not in links and not cache(d, x)
                   and not (without and os.path.realpath(os.path.join(d, x)) in without)]
        for n in names + links:
            if n != ".DS_Store":
                p = Path(d, n)
                out[nfc(p.relative_to(root))] = p
    return out


def digest(p):
    if p.is_symlink():
        return "link:" + nfc(os.readlink(p))
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ---------- diff
GITKEEP = re.compile(r"(?:^|/)\.git/(?:.*/)?(?:(?:objects|refs)/.+|HEAD|packed-refs)$")


def git_diff(backup, now):
    """커밋과 브랜치가 한쪽에만 있거나 다른 저장소. git status가 고치는 index는 보지 않는다."""
    old, new = ({k: digest(p) for k, p in files(r, frozenset(), onerror=unreadable).items() if GITKEEP.search(k)} for r in (backup, now))
    return sorted({re.match(r"(?:.*?/)?\.git(?=/)", k).group() for k in old.keys() | new.keys() if old.get(k) != new.get(k)})


def cmd_diff(a):
    if os.path.samefile(a.backup, a.now):
        die("백업과 지금 폴더가 같은 폴더임")
    try:
        return diff(a)
    except OSError as e:
        unreadable(e)


def diff(a):
    rawdir = tuple(nfc(x).strip("/") + "/" for x in a.raw_dir or ["raw"])
    for x in a.raw_dir or ():
        if not (a.backup / x).is_dir():
            die(f"백업에 원본 폴더가 없음: {x}")
    old = {k: digest(p) for k, p in files(a.backup, onerror=unreadable).items()}
    if not old:
        die("백업이 비었음")
    new = {k: digest(p) for k, p in files(a.now, onerror=unreadable).items()}
    trash = {digest(p) for p in files(a.trash, onerror=unreadable).values()} if a.trash else set()
    there = set(new.values())
    g = {k: [] for k in ("그대로", "옮김", "수정", "휴지통", "설명 안 됨")}
    for k, h in old.items():
        g["그대로" if new.get(k) == h else "휴지통" if h in trash and k not in new else "수정" if k in new
          else "옮김" if h in there else "설명 안 됨"].append(k)
    added = [k for k in new if k not in old]
    raw = [k for k in old if k.startswith(rawdir) and new.get(k) != old[k]] + [k for k in added if k.startswith(rawdir)]
    print(f"백업 {len(old)}개: " + ", ".join(f"{k} {len(v)}" for k, v in g.items()) + f" / 새 파일 {len(added)} (.git과 .DS_Store는 세지 않음)")
    for name in ("옮김", "수정", "설명 안 됨"):
        for k in g[name]:
            print(f"  {name}: {k}")
    for k in added:
        print(f"  새 파일: {k}")
    for k in raw:
        print(f"  원본이 달라짐: {k}")
    if not any((a.backup / x).is_dir() for x in rawdir):
        print("  주의: raw/가 없어 원본이 바뀌었는지 따로 보지 않았다. 원본 폴더를 --raw-dir로 알려 준다")
    git = git_diff(a.backup, a.now) if a.exact else []
    for k in git:
        print(f"  git 기록이 다름: {k}")
    bad = g["설명 안 됨"] or raw or git or (a.exact and (added or len(g["그대로"]) != len(old)))
    return 1 if bad else 0


# ---------- links
def body(p):
    """코드 블록과 인라인 코드를 뺀 글"""
    t = nfc(p.read_text(encoding="utf-8", errors="replace"))
    t = re.sub(r"(?ms)^\s*(```|~~~).*?^\s*\1\s*$", "", t)
    t = re.sub(r"(?s)<!--.*?-->", "", t)
    return re.sub(r"(?<!`)(`{1,2})(?!`)[^\n]*?(?<!`)\1(?!`)", "", t)


def wikilinks(t):
    for m in re.finditer(r"\[\[([^\]\n]+?)\]\]", t):
        s = re.split(r"\\?\||#", m.group(1))[0].strip()
        if s:
            yield s


def anchors(t):
    """[[페이지#제목]]의 (페이지, 마지막 제목)"""
    for m in re.finditer(r"\[\[([^\]\n|#]*)#([^\]\n]+?)\]\]", t):
        yield m.group(1).strip(), re.split(r"\\?\|", m.group(2))[0].split("#")[-1].strip()


def has_heading(t, h):
    if h.startswith("^"):
        return re.search(r"(?m)(?:^|\s)" + re.escape(h) + r"\s*$", t) is not None
    norm = lambda s: re.sub(r"[\s#|^:\[\]\\`*%]+", " ", re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)).strip().lower()
    t = re.sub(r"(?ms)^\s*(```|~~~).*?^\s*\1\s*$", "", t)
    return norm(h) in {norm(x) for x in re.findall(r"(?m)^#{1,6}\s+(.+?)\s*$", t)}


def rawlinks(t, html):
    """마크다운과 html 링크의 (경로, #뒤)"""
    attr = r"""(?:src|href)\s*=\s*["']([^"']+)["']"""
    pat = attr if html else attr + "|" + r"\]\(\s*(?:<([^>\n]+)>|([^)\s]+(?:\([^)\s]*\)[^)\s]*)*))" + r"|(?m:^ {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*<?([^>\s]+))"
    for m in re.finditer(pat, t):
        s = next(x for x in m.groups() if x)
        if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//", s):
            path, _, h = s.partition("#")
            yield nfc(unquote(path)), nfc(unquote(h))


def pathlinks(t, html):
    return (s for s, _ in rawlinks(t, html) if s)


def has_slug(t, h):
    """[글](페이지.md#제목). 변환기마다 다른 기호와 대소문자는 무시한다."""
    norm = lambda s: re.sub(r"[\W_]+", "", s).lower()
    ids = re.findall(r"""<[^>]+\s(?:id|name)\s*=\s*["']([^"']+)["']|\{#([^}\s]+)\}""", t)
    t = re.sub(r"(?ms)^\s*(```|~~~).*?^\s*\1\s*$", "", t)
    heads = re.findall(r"(?m)^#{1,6}\s+(.+?)\s*$", t) + re.findall(r"(?m)^(\S.*)\n(?:=+|-+)\s*$", t)
    heads = [re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"\s*\{#[^}]*\}", "", x)) for x in heads]
    heads = [norm(x) for x in heads]
    m = re.fullmatch(r"(.+)-(\d+)", h)   # 같은 제목이 여럿이면 뒤에 번호가 붙는다
    return norm(h) in heads or norm(h) in {norm(a or b) for a, b in ids} or bool(m and heads.count(norm(m[1])) > 1 and int(m[2]) <= heads.count(norm(m[1])))


class Index:
    def __init__(self, paths):
        self.paths, self.by = set(paths), {}
        for k in self.paths:
            self.by.setdefault(k.rsplit("/", 1)[-1].lower(), []).append(k)

    def find(self, target, src=""):
        """볼트 루트 경로, 같은 폴더 기준 경로, 끝부분이 같은 경로 순으로 찾는다."""
        t = target.strip("/")
        for c in (t + ".md", t):
            near = os.path.normpath(os.path.join(os.path.dirname(src), c))
            for exact in (c, near):
                if exact in self.paths:
                    return [exact]
            hit = [k for k in self.by.get(c.rsplit("/", 1)[-1].lower(), []) if ("/" + k.lower()).endswith("/" + c.lower())]
            if hit:
                return hit
        return []


def link_problems(root, wiki, allf, base, old, was=""):
    """allf: {볼트 상대 경로: 실제 파일}, base: 위키 폴더의 실제 위치(지금 폴더나 백업), was: 옮기기 전 상대 경로"""
    idx, bad = Index(allf), []
    names = {x.rsplit("/", 1)[-1] for x in (wiki, was) if x}
    ours = lambda s: any(f"/{n}/" in f"/{s}" for n in names)

    def exists(rel):
        rel = os.path.normpath(rel)
        if wiki == ".":
            return (base / rel).exists()
        return (base / rel[len(wiki) + 1:] if (rel + "/").startswith(wiki + "/") else root / rel).exists()
    for k, p in sorted(allf.items()):
        ext, inside = k.rsplit(".", 1)[-1].lower(), wiki == "." or k.startswith(wiki + "/")
        if ext not in (("md", "html") if inside else ("md",)) or p.is_symlink():
            continue
        t = body(p)
        for s in wikilinks(t) if ext == "md" else ():
            hit = idx.find(s, k)
            if inside and not hit:
                bad.append(f"  깨짐: {k} → {s}")
            elif inside and len(hit) > 1:
                bad.append(f"  여러 곳: {k} → {s} ({', '.join(sorted(hit)[:4])})")
            elif not inside and not hit and (ours(s) or (old and old.find(s))):
                bad.append(f"  밖에서 깨짐: {k} → {s}")
        for s, h in anchors(t) if ext == "md" else ():
            hit = idx.find(s, k) if s else [k]
            if len(hit) == 1 and hit[0].endswith(".md") and (inside or hit[0].startswith(wiki + "/")):
                if not has_heading(nfc(allf[hit[0]].read_text(encoding="utf-8", errors="replace")), h):
                    bad.append(f"  제목 없음: {k} → {s}#{h}")
        for s in pathlinks(t, ext == "html"):
            if not exists(s.lstrip("/")) and not (os.path.exists(s) if s.startswith("/") else exists(os.path.join(os.path.dirname(k), s))):
                if inside or ours(s):
                    bad.append(f"  {'깨짐' if inside else '밖에서 깨짐'}: {k} → {s}")
        for s, h in rawlinks(t, False) if ext == "md" else ():
            near = os.path.normpath(os.path.join(os.path.dirname(k), s)) if s else k
            hit = next((x for x in (near, s.lstrip("/")) if x in allf), None)
            if h and hit and hit.endswith(".md") and (inside or hit.startswith(wiki + "/")):
                if not has_slug(nfc(allf[hit].read_text(encoding="utf-8", errors="replace")), h):
                    bad.append(f"  제목 없음: {k} → {s}#{h}")
    return list(dict.fromkeys(bad))


def cmd_links(a):
    root, wiki = a.vault, os.path.normpath(nfc(a.wiki).strip("/"))
    if not (root / wiki).is_dir():
        die(f"위키 폴더가 없음: {wiki}")
    src = os.path.normpath(nfc(a.source).strip("/")) if a.source else wiki
    if a.source and not a.backup:
        die("--from은 --backup과 함께 준다")
    if src != wiki and "." in (src, wiki):
        die("--from과 위키 경로에는 저장소 자체(.)를 쓸 수 없음")
    allf, before = files(root, SKIP, (a.backup, a.trash)), []   # 볼트 안에 둔 백업이 뺀 페이지 행세를 하지 않게
    old = files(a.backup, SKIP) if a.backup else None
    pre, was_pre = ("" if x == "." else x + "/" for x in (wiki, src))
    idx = Index(was_pre + k for k in old) if old else None
    bad = link_problems(root, wiki, allf, root / wiki, idx, src)
    if old:
        was = {k: p for k, p in allf.items() if pre and not k.startswith(pre)} | {was_pre + k: p for k, p in old.items()}
        had = {re.sub(r"^(  [^:]+: )" + re.escape(was_pre), lambda m: m[1] + pre, x) if was_pre != pre else x
               for x in link_problems(root, src, was, a.backup, idx, wiki)}   # 옮긴 뒤의 이름으로 맞춘다
        gone = {x.split(" → ", 1)[1] for x in had - set(bad) if x.startswith("  깨짐")}   # 원래 페이지에서 없어지고 깨진 채 옮겨 간 링크
        known = lambda x: x in had or (x.startswith("  깨짐") and x.split(" → ", 1)[1] in gone)
        bad, before = [x for x in bad if not known(x)], [x for x in bad if known(x)]
    print(f"링크 문제 {len(bad)}건")
    print("\n".join(bad))
    if before:
        print(f"전부터 있던 문제 {len(before)}건 (종료 코드에 넣지 않음)")
        print("\n".join(before))
    return 1 if bad else 0


# ---------- lost
NUM = re.compile(r"(?<![\w.])([−-]?\d+(?:,\d+)*(?:\.\d+)?)\s?(%p|%|‰|°C|℃|Ω|(?![A-Z]{4})[µμ]?[A-Za-z]+(?:/[A-Za-z]+)?|만 원|억 원|조 원|원(?!문)|개|장|건|번|회|배|볼|엔|명|시간|분|초|일(?! 때)|주)?")
URL = re.compile(r"https?://(?:\([^\s<>\"\]()]*\)|[^\s<>\"\]()])+")   # 짝이 안 맞는 ) 에서 끝난다


DOI = re.compile(r"\b10\.\d{4,9}/[^\s<>\"\]|]+")
ARXIV = re.compile(r"(?i)arxiv(?:\.org/(?:abs|pdf)/|\s*:\s*)(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?")
SCI = re.compile(r"(?<![\w.])([−-]?\d+(?:\.\d+)?)\s?(?:[eE]|[×x·*]\s?10\s?\^?)\s?\{?([−+-]?\d+)\}?(?![\w.])")
# 부품 번호, 규격, 커밋: 글자로 시작하고 숫자가 있는 4자 이상, 또는 7자 이상 16진수. 다음 줄은 시편, 판, 로트 번호(S-3, v1.2.3, 24-0817-B)
IDENT = re.compile(r"(?<![A-Za-z0-9_./-])(?:(?=[A-Za-z_-]*\d)[A-Za-z][A-Za-z0-9_-]{3,}|(?=\d*[a-f])[0-9a-f]{7,40}"
                   r"|[A-Z]{1,3}-\d+|v?\d+(?:\.\d+){2,}|\d+-[A-Z]+\d*|(?=[\d-]*[A-Za-z])\d+(?:-[A-Za-z0-9]+){2,})(?![A-Za-z0-9_-])")
SRCDIR = re.compile(r"(?:^|/)((?:출처|참고문헌|raw|sources?|references?|refs|literature)/.+)")


HIDE = "(가림)"
_KEY = r"(?<![A-Za-z])(password|passwd|passphrase|pwd|id\s*/\s*pw|secret|(?:api|access|private)[ _-]?key|(?:access|auth|bearer|api)[ _-]?token|비밀번호|패스워드|비번|암호)(?![A-Za-z])"
SECRET = re.compile(rf"(?i){_KEY}(?:(?=.*\d)|[\s*`\"']*[:=|][\s*`\"']*[^\s*`\"'|]).*")
# token과 PW는 토큰 수, 펄스 폭일 수도 있어 값 모양까지 본다
WEAK = re.compile(r"""(?i)(?<![A-Za-z])(token|pw|토큰|인증키)(?![A-Za-z])((?:[\s*`"']*[:=|]|[은는이가]?\s)[\s*`"']*)"""
                  r"""(?![\d.,]+[A-Za-zµμ%/]{0,4}(?:[\s,;)|]|$))(?=[^\s`"'|]*\d)(?=[^\s`"'|]*[A-Za-z])[^\s`"'|]{6,}""")
PWNUM = re.compile(r"(?i)(?<![A-Za-z])(pw\s*[:=]\s*)\d{6,}")
SHAPE = re.compile(r"\b(?:gh[pousr]_\w{20,}|github_pat_\w{20,}|sk-[\w-]{16,}|xox[a-z]-[\w-]{10,}|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{30,}|eyJ[\w-]+\.[\w-]+\.[\w-]+)")
URLUSER = re.compile(r"(?<=://)[^/\s@]+:[^/\s@]+@")
URLKEY = re.compile(r"""(?i)([?&#;][\w.-]*(?:token|key|secret|signature|sig|credential|password|passwd|pwd|auth)=)[^&\s)>\]"'#]+""")
NEXT = re.compile(rf"""(?i)(?:^[\s#*>|-]*{_KEY}[\s*`"':=]*|(?:{_KEY}|(?<![A-Za-z])(?:token|pw|토큰|인증키))[\s*`"']*[:=][\s*`"']*)$""")


def mask_url(s):
    return URLKEY.sub(r"\1" + HIDE, URLUSER.sub(HIDE + "@", s))


def mask(s):
    s = SHAPE.sub(HIDE, mask_url(s))
    s = PWNUM.sub(r"\1" + HIDE, WEAK.sub(r"\1\2" + HIDE, s))
    m = SECRET.search(s)
    return s[:m.end(1)] + " " + HIDE if m else s


def masked_lines(t):
    """(줄, 비밀값을 가린 줄). 값이 다음 줄에 있거나 개인 키 묶음이면 줄째 가린다."""
    after = block = False
    for line in t.splitlines():
        line = line.strip()
        if "PRIVATE KEY-----" in line:
            block = "BEGIN" in line
            yield line, HIDE
        elif block or (after and re.search(r"\w", line) and not line.startswith(("```", "~~~"))):
            after = False
            yield line, HIDE
        else:
            after = bool(NEXT.search(line)) or (after and not re.sub(r"^(?:```|~~~).*", "", line).strip("|-: "))
            yield line, mask(line)


def text(p):
    """페이지의 글. 노트북은 셀과 글자 출력만"""
    t = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix == ".ipynb":
        try:
            out = []
            for c in json.loads(t).get("cells", []):
                out.append(c.get("source", ""))
                out += [o.get("text") or o.get("data", {}).get("text/plain", "") for o in c.get("outputs", [])]
            t = "\n".join("".join(x) for x in out)
        except (ValueError, AttributeError, TypeError):
            pass
    return nfc(t).replace("\u00b5", "\u03bc")


def values(line):
    """한 줄의 숫자와 식별자"""
    out = []
    c = re.sub(r"\]\([^)]*\)|\[\[[^\]|]*\|?|https?://\S+", " ", line)
    c = ARXIV.sub(" ", DOI.sub(" ", c))
    c = re.sub(r"\d{4}-\d{2}(?:-\d{2})?|_\d{6}|^\s*(?:#+\s*)?\d+\.\s", " ", c)
    for n, e in SCI.findall(c):
        out.append(f"{n}e{int(e.replace('−', '-'))}".replace("−", "-"))
    c = SCI.sub(" ", c)
    out += IDENT.findall(c)
    c = IDENT.sub(" ", c)
    for n, u in NUM.findall(c):
        n = n.replace(",", "").replace("−", "-")
        if u or len(n.lstrip("-")) > 1:
            out.append(n + re.sub("[μµ]m", "um", u).replace("℃", "°C"))
    return out


def facts(p):
    """(숫자와 식별자 {값: (가린 문맥, 값을 보여도 되나)}, 출처)"""
    t = text(p)
    src = {"doi:" + d.rstrip(").,;").lower() for d in DOI.findall(t)} | {"arxiv:" + x for x in ARXIV.findall(t)}
    src |= {u for u in (u.rstrip(".,;").rstrip("/") for u in URL.findall(t)) if not DOI.search(u) and not ARXIV.search(u)}
    for s in [*wikilinks(t), *pathlinks(t, False)]:
        m = SRCDIR.search(s)
        if m:
            src.add(re.sub(r"\.md$", "", m.group(1)))
    t = re.sub(r"\A---\n.*?\n---\n", "", t, flags=re.S)
    nums = {}
    for line, shown in masked_lines(t):
        safe = set(values(shown))
        for x in values(line):
            nums.setdefault(x, (shown, x in safe))
    return nums, src


UNITS = {"rpm", "min", "mol", "ppm", "ppb", "bar", "mbar", "torr", "rad", "sec", "hours", "days", "cycles", "wt", "vol"}


def cmd_lost(a):
    if bool(a.pages) == bool(a.backup):
        die("뺄 페이지와 --backup 중 하나만 준다")
    sub = os.path.normpath(nfc(a.pages_dir).strip("/"))

    def pages(root):
        return {k: p for k, p in files(root, SKIP).items() if (sub == "." or k.startswith(sub + "/")) and k.endswith((".md", ".rst", ".ipynb"))}
    now = pages(a.wiki)
    repos = {nfc(d.parent.relative_to(r)) + "/" for r in (a.wiki, a.backup) if r for d in r.glob("**/.git") if d.parent != r}
    if a.backup:
        gone = pages(a.backup)
        if not gone:
            die(f"백업에 페이지가 없음: {a.pages_dir}")
    else:
        drop = {os.path.normpath(nfc(x)) for x in a.pages}
        drop = {x if x in now else os.path.normpath(sub + "/" + x) for x in drop}   # 페이지 폴더 기준 경로도 받는다
        for x in sorted(drop - set(now)):
            die(f"그런 페이지가 없음: {x}")
        gone = {k: now.pop(k) for k in drop}
    for x in sorted(repos if a.backup else ()):
        print(f"안에 든 저장소는 세지 않음: {x}")
        gone = {k: p for k, p in gone.items() if not k.startswith(x)}
    keep_n, keep_s = set(), set()
    for p in now.values():
        n, s = facts(p)
        keep_n |= set(n); keep_s |= s
    bare = {m[0] for m in (re.match(r"-?\d+(?:\.\d+)?", x) for x in keep_n) if m}

    def kept(x):   # "412 stations"처럼 뒤가 보통 낱말이면 숫자만 견준다
        m = re.fullmatch(r"(-?\d[\d.]+)([a-z]{3,})", x)
        return x in keep_n or bool(m and m[2] not in UNITS and m[1] in bare)
    total = 0
    print("남는 페이지에 없는 것 (숫자에는 부품 번호와 커밋 같은 식별자도 들어감. 단위 없는 한 자리 수, 2026-01-02 꼴 날짜, L1처럼 짧은 번호는 세지 않음)")
    for k in sorted(gone):
        n, s = facts(gone[k])
        ln = {x: c for x, c in n.items() if not kept(x)}
        ls = sorted(x for x in s - keep_s if not (x.startswith("doi:") and any(y.startswith(x + "-") for y in keep_s)))   # 줄여 쓴 DOI
        total += len(ln) + len(ls)
        if a.backup and not ln and not ls:
            continue
        print(f"\n## {k}: 숫자 {len(ln)}/{len(n)}, 출처 {len(ls)}/{len(s)}")
        for x in ls:
            print(f"  출처: {mask_url(x)}")
        rows = {}
        for x, (c, safe) in ln.items():
            rows.setdefault(c, []).append(x if safe else HIDE)
        for c, xs in rows.items():
            print(f"  숫자: {', '.join(dict.fromkeys(xs))}\n    문맥: {c[:160]}")
    return 1 if total else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("diff"); d.add_argument("backup", type=Path); d.add_argument("now", type=Path)
    d.add_argument("--trash", type=Path); d.add_argument("--exact", action="store_true"); d.add_argument("--raw-dir", action="append"); d.set_defaults(f=cmd_diff)
    l = sub.add_parser("links"); l.add_argument("vault", type=Path); l.add_argument("wiki")
    l.add_argument("--backup", type=Path); l.add_argument("--trash", type=Path); l.add_argument("--from", dest="source"); l.set_defaults(f=cmd_links)
    o = sub.add_parser("lost"); o.add_argument("wiki", type=Path); o.add_argument("pages", nargs="*")
    o.add_argument("--backup", type=Path); o.add_argument("--pages-dir", default="wiki"); o.set_defaults(f=cmd_lost)
    a = ap.parse_args()
    for k in ("backup", "now", "trash", "vault"):
        p = getattr(a, k, None)
        if p is not None and not p.is_dir():
            die(f"폴더가 없음: {p}")
    if a.cmd == "lost" and not a.wiki.is_dir():
        die(f"폴더가 없음: {a.wiki}")
    sys.exit(a.f(a))


if __name__ == "__main__":
    main()
