import os, shutil, subprocess, sys, unicodedata, pytest
from pathlib import Path
CHK = Path(__file__).resolve().parents[1]/"scripts/check.py"
def run(*a):
    r = subprocess.run([sys.executable, str(CHK), *map(str,a)], capture_output=True, text=True)
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout
def w(p, s): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(s)
@pytest.fixture
def v(tmp_path):
    v = tmp_path/"vault"; k = v/"보관/foo"
    w(k/"wiki/index.md", "[[보관/foo/wiki/출처/A|A]] | 표 [[보관/foo/wiki/계획\\|계획]] |\n")
    w(k/"wiki/출처/A.md", "x\n"); w(k/"wiki/계획.md", "p\n"); w(k/"raw/d.csv", "1,2\n")
    os.symlink("CLAUDE.md", k/"AGENTS.md"); w(k/"CLAUDE.md", "`[[없는 예시]]`\n```\n[[없는 예시2]]\n```\n")
    return v
def test_links_ok(v):
    assert run("links", v, "보관/foo")[0] == 0
def test_links_broken_md_img_html(v):
    w(v/"보관/foo/wiki/b.md", "[[없음]] ![[no.png]] [a](<없는 파일.md>) ![](x%20y.png) [웹](https://a.b)\n")
    w(v/"보관/foo/wiki/c.html", '<img src="gone.png"><a href="#x">')
    c, o = run("links", v, "보관/foo"); assert c == 1
    for s in ("없음","no.png","없는 파일.md","x y.png","gone.png"): assert s in o
    assert "a.b" not in o
def test_links_ambiguous(v):
    w(v/"프로젝트/bar/wiki/계획.md", "q\n"); w(v/"보관/foo/wiki/b.md", "[[wiki/계획]]\n")
    c, o = run("links", v, "보관/foo"); assert c == 1 and "여러 곳" in o
def test_links_inbound(v, tmp_path):
    b = tmp_path/"bak"; shutil.copytree(v/"보관/foo", b, symlinks=True)
    w(v/"메모.md", "[[프로젝트/foo/wiki/index]] [[계획]] [[상관없는 깨진 링크]]\n")
    (v/"보관/foo/wiki/계획.md").unlink(); w(v/"보관/foo/wiki/index.md", "ok\n")
    c, o = run("links", v, "보관/foo", "--backup", b)
    assert c == 1 and "프로젝트/foo/wiki/index" in o and "메모.md" in o and "→ 계획" in o and "상관없는" not in o
def test_links_nfd(v):
    w(v/"보관/foo/wiki"/unicodedata.normalize("NFD","한글.md"), "# 절\n"); w(v/"보관/foo/wiki/b.md", "[[보관/foo/wiki/한글#절|h]]\n")
    assert run("links", v, "보관/foo")[0] == 0
def test_diff(v, tmp_path):
    k = v/"보관/foo"; b = tmp_path/"bak"; t = tmp_path/"trash"; shutil.copytree(k, b, symlinks=True)
    assert run("diff", b, k, "--exact")[0] == 0
    w(k/"wiki/index.md", "new\n"); assert run("diff", b, k, "--exact")[0] == 1
    t.mkdir(); shutil.move(k/"wiki/계획.md", t/"계획.md"); assert run("diff", b, k, "--trash", t)[0] == 0
    (t/"계획.md").unlink(); c, o = run("diff", b, k, "--trash", t); assert c == 1 and "계획.md" in o
def test_diff_raw(v, tmp_path):
    k = v/"보관/foo"; b = tmp_path/"bak"; shutil.copytree(k, b, symlinks=True)
    w(k/"raw/d.csv", "9\n"); c, o = run("diff", b, k); assert c == 1 and "원본이 달라짐" in o
def test_lost(v):
    k = v/"보관/foo"
    w(k/"wiki/old.md", "---\nupdated: 2026-12-01\n---\n1. 폭 0.35 µm, 1,200 원, 온도 75 °C (2026-12-16) [[wiki/출처/A]] [[wiki/출처/B]] https://x.y/z\n")
    w(k/"wiki/판단 근거.md", "폭 0.35µm, 1200원 [[보관/foo/wiki/출처/A|A]]\n")
    c, o = run("lost", k, "wiki/old.md"); assert c == 1
    assert "75°C" in o and "출처/B" in o and "x.y/z" in o
    for s in ("0.35", "1200", "출처/A", "2026"): assert s not in o.replace(o.split("\n")[0], "").split("문맥")[0]
def test_bad_path(v):
    c, o = run("links", v, "보관/nope"); assert c == 2
    c, o = run("lost", v/"보관/foo", "wiki/nope.md"); assert c == 2

# ---------- 범용
def lost_part(o): return "\n".join(l for l in o.splitlines()[1:] if "문맥" not in l)
def test_lost_engineering_tokens(v):
    k = v/"보관/foo"
    w(k/"wiki/old.md", "부품 XC7Z010 과 LM317T, 규격 ISO-26262, 커밋 3fa9c1e, 누설 1.2e-5 A, 농도 3.4×10^15 cm, 하중 12 kN, doi:10.1000/ab.12, arXiv:2401.01234v2\n")
    w(k/"wiki/keep.md", "부품 LM317T 하중 12kN\n")
    c, o = run("lost", k, "wiki/old.md"); p = lost_part(o); assert c == 1
    for s in ("XC7Z010", "ISO-26262", "3fa9c1e", "1.2e-5", "3.4e15", "10.1000/ab.12", "arxiv:2401.01234"): assert s in p, s
    for s in ("LM317T", "12kN"): assert s not in p, s
def test_lost_doi_same_in_url_and_text(v):
    k = v/"보관/foo"
    w(k/"wiki/old.md", "https://doi.org/10.1000/AB.12 https://arxiv.org/abs/2401.01234\n"); w(k/"wiki/keep.md", "doi: 10.1000/ab.12, arXiv:2401.01234\n")
    c, o = run("lost", k, "wiki/old.md"); assert c == 0, o
def test_lost_other_dirs(tmp_path):
    k = tmp_path/"proj"
    w(k/"docs/plan.md", "75 °C [[docs/sources/B]] [s](sources/C.md)\n"); w(k/"docs/index.md", "x\n")
    c, o = run("lost", k, "docs/plan.md", "--pages-dir", "docs"); assert c == 1 and "75°C" in o and "sources/B" in o and "sources/C" in o
    c, o = run("lost", k, "docs/plan.md", "--pages-dir", "."); assert c == 1 and "75°C" in o
def test_diff_other_raw_dir(tmp_path):
    k = tmp_path/"p"; b = tmp_path/"b"; w(k/"data/a.csv", "1\n"); shutil.copytree(k, b); w(k/"data/a.csv", "2\n")
    assert run("diff", b, k)[0] == 0
    c, o = run("diff", b, k, "--raw-dir", "data"); assert c == 1 and "원본이 달라짐" in o
    assert run("diff", b, k, "--raw-dir", "nope")[0] == 2
def test_links_plain_repo_root(tmp_path):
    k = tmp_path/"repo"; w(k/"wiki/index.md", "[a](a.md) [b](gone.md)\n"); w(k/"wiki/a.md", "x\n")
    c, o = run("links", k, "."); assert c == 1 and "gone.md" in o and "→ a.md" not in o

# ---------- 보완
def test_lost_frontmatter_sources(v):
    k = v/"보관/foo"
    w(k/"wiki/old.md", '---\nupdated: 2026-12-01\nsources: ["[[wiki/출처/Z]]", "https://only.here/a"]\n---\nx\n')
    c, o = run("lost", k, "wiki/old.md"); assert c == 1 and "출처/Z" in o and "only.here/a" in o and "2026" not in lost_part(o)
def test_lost_backup_sees_trimmed_page(v, tmp_path):
    k = v/"보관/foo"; w(k/"wiki/result.md", "최고 71 °C, 두께 2.5 mm\n"); w(k/"wiki/old.md", "하중 12 kN\n")
    b = tmp_path/"bak"; shutil.copytree(k, b, symlinks=True)
    assert run("lost", k, "--backup", b)[0] == 0
    w(k/"wiki/result.md", "최고 71 °C\n"); (k/"wiki/old.md").unlink()
    c, o = run("lost", k, "--backup", b); assert c == 1
    assert "2.5mm" in o and "12kN" in o and "71°C" not in lost_part(o) and "wiki/index.md" not in o
def test_lost_needs_pages_or_backup(v):
    assert run("lost", v/"보관/foo")[0] == 2
def test_links_html_img_in_md(v):
    w(v/"보관/foo/wiki/b.md", '<img src="gone.png" width=300>\n')
    c, o = run("links", v, "보관/foo"); assert c == 1 and "gone.png" in o
def test_lost_url_followed_by_text(v):
    k = v/"보관/foo"
    w(k/"wiki/old.md", "[a](https://a.b/x.pdf)은 [b](https://a.b/y_(z).html)의 (https://a.b/w)는\n")
    w(k/"wiki/keep.md", "[a](https://a.b/x.pdf) [b](https://a.b/y_(z).html) https://a.b/w\n")
    c, o = run("lost", k, "wiki/old.md"); assert c == 0, o
def test_links_anchor(v):
    k = v/"보관/foo/wiki"
    w(k/"출처/A.md", "# 큰 제목\n## 판정 규칙 (2026-12-16, 실측 전)\n### C. [[보관/foo/wiki/index|색인]] 보기\n본문 ^blk1\n```\n# 코드 속\n```\n")
    ok = "[[보관/foo/wiki/출처/A#판정 규칙 (2026-12-16, 실측 전)|a]] [[보관/foo/wiki/출처/A#큰 제목#판정 규칙 (2026-12-16, 실측 전)]] [[보관/foo/wiki/출처/A#^blk1]] | [[보관/foo/wiki/출처/A#큰 제목\\|t]] |\n# 여기\n[[#여기]]\n"
    w(k/"b.md", ok); c, o = run("links", v, "보관/foo"); assert c == 0, o
    w(k/"b.md", ok + "[[보관/foo/wiki/출처/A#없는 제목|a]] [[#저기]] [[보관/foo/wiki/출처/A#코드 속]]\n")
    c, o = run("links", v, "보관/foo"); assert c == 1 and o.count("제목 없음") == 3 and "없는 제목" in o and "저기" in o
def test_links_anchor_from_outside(v):
    w(v/"메모.md", "[[보관/foo/wiki/index#사라진 절]] [[메모#상관없음]]\n")
    c, o = run("links", v, "보관/foo"); assert c == 1 and "사라진 절" in o and "상관없음" not in o
def test_links_backup_splits_old_and_new(v, tmp_path):
    k = v/"보관/foo"
    w(k/"wiki/b.md", "[[옛날부터 없음]] ![](old.png) [p](계획.md) [r](/보관/foo/wiki/계획.md) [out](../../../메모.md)\n"); w(v/"메모.md", "x\n")
    b = tmp_path/"bak"; shutil.copytree(k, b, symlinks=True)
    c, o = run("links", v, "보관/foo", "--backup", b); assert c == 0 and "옛날부터 없음" in o and "old.png" in o, o
    assert run("links", v, "보관/foo")[0] == 1
    (k/"wiki/계획.md").unlink()
    w(k/"wiki/새 페이지.md", "[[옛날부터 없음]]\n")
    c, o = run("links", v, "보관/foo", "--backup", b); assert c == 1
    new, old = o.split("전부터 있던 문제")
    assert "b.md → 계획.md" in new and "/보관/foo/wiki/계획.md" in new and "새 페이지.md → 옛날부터 없음" in new
    assert "old.png" in old and "old.png" not in new and "메모.md" not in o
def test_links_absolute_file(v, tmp_path):
    w(tmp_path/"ext.txt", "x"); w(v/"보관/foo/wiki/b.md", f"[a]({tmp_path}/ext.txt)\n")
    c, o = run("links", v, "보관/foo"); assert c == 0, o
def test_lost_url_trailing_slash(v):
    k = v/"보관/foo"
    w(k/"wiki/old.md", "https://a.b/x/\n"); w(k/"wiki/keep.md", "https://a.b/x\n")
    c, o = run("lost", k, "wiki/old.md"); assert c == 0, o


def test_links_markdown_anchor(tmp_path):
    r = tmp_path/"repo"
    w(r/"p/docs/a.md", "# Why 0.65 g, not 0.80\n## 설치 방법!\n<a id=\"old\"></a>\n## Named {#custom}\nSetext\n---\n## [Link](x.md) `code`\n## Dup\n## Dup\n`## In code`\n")
    w(r/"p/docs/x.md", "[a](a.md#why-065-g-not-080) [b](a.md#설치-방법) [c](a.md#old) [d](a.md#custom) [e](a.md#setext) [f](a.md#link-code) [g](a.md#dup-1) [h](#여기)\n# 여기\n[i](https://e.com/z.md#no)\n")
    w(r/"other/m.md", "[o](../p/docs/a.md#dup)\n")
    assert run("links", r, "p") == (0, "링크 문제 0건\n\n")
    w(r/"p/docs/y.md", "[a](a.md#nope) [b](#없음)\n"); w(r/"other/m.md", "[o](../p/docs/a.md#gone)\n")
    c, o = run("links", r, "p")
    assert c == 1 and all(s in o for s in ("a.md#nope", "#없음", "a.md#gone")) and "문제 3건" in o

def test_diff_warns_without_raw(tmp_path):
    b, k = tmp_path/"b", tmp_path/"k"
    for d in (b, k): w(d/"data/x.csv", "1\n")
    assert "--raw-dir" in run("diff", b, k)[1] and "--raw-dir" not in run("diff", b, k, "--raw-dir", "data")[1]

def test_lost_hides_secrets(v):
    w(v/"보관/foo/wiki/계획.md", "포털 user lab, password `Hx7-placeholder-99`.\nAPI key: abcd1234efgh\n비밀번호는 qwer1234\n전류 77 mA. secret 없음\n")
    c, o = run("lost", v/"보관/foo", "wiki/계획.md")
    assert c == 1 and "가림" in o and "77mA" in o and not any(s in o for s in ("Hx7", "abcd1234", "qwer1234"))

def test_links_backup_inside_vault(v):
    k = v/"보관/foo"; b = v/"backup/foo-1"; t = v/"trash"; shutil.copytree(k, b, symlinks=True)
    t.mkdir(); shutil.move(k/"wiki/계획.md", t/"계획.md"); w(k/"wiki/index.md", "[[계획]]\n")
    c, o = run("links", v, "보관/foo", "--backup", b, "--trash", t)
    assert c == 1 and "깨짐: 보관/foo/wiki/index.md → 계획" in o

def test_links_old_broken_link_moved_to_new_page(v, tmp_path):
    k = v/"보관/foo"; w(k/"wiki/계획.md", "[[없는 문서]]\n"); b = tmp_path/"bak"; shutil.copytree(k, b, symlinks=True)
    w(k/"wiki/계획.md", "p\n"); w(k/"wiki/index.md", "[[없는 문서]]\n")
    c, o = run("links", v, "보관/foo", "--backup", b)
    assert c == 0 and "전부터 있던 문제 1건" in o
    w(k/"wiki/index.md", "[[없는 문서]] [[새로 깨짐]]\n"); assert run("links", v, "보관/foo", "--backup", b)[0] == 1

def test_graft_is_skipped_only_when_cache(v):
    w(v/"보관/foo/wiki/graft/이식편.md", "강도 77 MPa\n"); a = ("lost", v/"보관/foo", "wiki/graft/이식편.md")
    assert "77MPa" in run(*a)[1]
    w(v/"보관/foo/wiki/graft/.graph/x", "1"); assert run(*a)[0] == 2

def test_lost_page_path_from_pages_dir(tmp_path):
    k = tmp_path/"k"; w(k/"docs/a/b.md", "강도 77 MPa\n"); w(k/"docs/c.md", "x\n")
    for page in ("docs/a/b.md", "a/b.md", "./docs/a/b.md"):
        assert "77MPa" in run("lost", k, page, "--pages-dir", "docs")[1]
    assert run("lost", k, "없음.md", "--pages-dir", "docs")[0] == 2

def test_links_reference_comment_code(tmp_path):
    r = tmp_path/"r"
    w(r/"p/a.md", "[모델][card] [x]( gone2.md )\n\n[card]: notes/gone.md\n[^1]: 각주.md\n<!-- [a](no1.md) -->\n``[b](no2.md)`` `[c](no3.md)`\n## Run\n## Dup\n## Dup\n[r](#run-2026) [d](#dup-1) [e](#dup-9)\n")
    c, o = run("links", r, "p")
    assert c == 1 and "gone.md" in o and "gone2.md" in o and "#run-2026" in o and "#dup-9" in o and "문제 4건" in o, o

def test_lost_rst_and_notebook(tmp_path):
    b, k = tmp_path/"b", tmp_path/"k"; w(k/"wiki/a.md", "x\n"); w(b/"wiki/a.md", "x\n")
    w(b/"wiki/old.rst", "값 7.77 mm https://doi.org/10.1000/abc\n")
    w(b/"wiki/n.ipynb", '{"cells":[{"source":["lr = 0.0123"],"outputs":[{"text":["MAE 8.88\\n"]},{"data":{"text/plain":["9.99 kW"],"image/png":"iVBOR777777"}}]}]}')
    c, o = run("lost", k, "--backup", b)
    assert c == 1 and all(s in o for s in ("7.77", "10.1000/abc", "0.0123", "8.88", "9.99")) and "iVBOR" not in o

def test_lost_lot_version_units(tmp_path):
    k = tmp_path/"k"
    w(k/"wiki/keep.md", "로트 24-0817-A, v1.2.2, S-2, 412 stops, 1,204,331 rows, 5 \u03bcM, 10-20 min\n")
    w(k/"wiki/drop.md", "로트 24-0817-B, v1.2.3, S-3, 412 stations, 1,204,331 training rows, 5 \u00b5M, 10-20 min, 412 rpm\n")
    o = run("lost", k, "wiki/drop.md")[1]
    assert all(s in o.split("문맥")[0] for s in ("24-0817-B", "v1.2.3", "S-3", "412rpm")) and "숫자 4/" in o, o

def test_lost_part_number_with_korean_particle(tmp_path):
    k = tmp_path/"k"; w(k/"wiki/keep.md", "x\n")
    w(k/"wiki/drop.md", "부품은 SN74HC00N을 쓴다. 규격은 SPP-024A의 값이고 로트는 24-0817-B다.\n")
    o = run("lost", k, "wiki/drop.md")[1].split("문맥")[0]
    assert "SN74HC00N" in o and "SPP-024A" in o and "24-0817-B" in o

def test_lost_false_alarms(tmp_path):
    b, k = tmp_path/"b", tmp_path/"k"
    w(b/"wiki/a.md", "Kim 2022 원문. 본딩 1.28일 때. [10.4121/845aa72c](https://doi.org/10.4121/845aa72c-e96d)\n"); w(b/"lib/x/.git/HEAD", "x"); w(b/"lib/x/README.md", "77 MPa\n")
    w(k/"wiki/b.md", "Kim 2022의 원문. 본딩 1.28에서. https://doi.org/10.4121/845aa72c-e96d\n")
    c, o = run("lost", k, "--backup", b, "--pages-dir", ".")
    assert c == 0 and "lib/x/" in o, o
    w(b/"wiki/a.md", "값 300원, 3일, https://doi.org/10.4121/845aa72\n"); o = run("lost", k, "--backup", b, "--pages-dir", ".")[1]
    assert "300원" in o and "3일" in o and "845aa72\n" in o

def test_lost_year_and_acronym(tmp_path):
    b, k = tmp_path/"b", tmp_path/"k"
    w(b/"wiki/a.md", "Oprins 2016, IEEE 자료. 30 BEOL. 5 VDC, 1,200 rpm\n"); w(k/"wiki/b.md", "Oprins 2016 자료. 30.\n")
    o = run("lost", k, "--backup", b, "--pages-dir", ".")[1]
    assert "2016IEEE" not in o and "30BEOL" not in o and "5VDC" in o and "1200rpm" in o.replace(",", ""), o

def test_diff_several_raw_dirs(tmp_path):
    b, k = tmp_path/"b", tmp_path/"k"
    for d in (b, k):
        w(d/"data/a.csv", "1\n"); w(d/"자료/b.txt", "1\n")
    assert run("diff", b, k, "--raw-dir", "data", "--raw-dir", "자료")[0] == 0
    w(k/"자료/b.txt", "2\n")
    assert run("diff", b, k, "--raw-dir", "data", "--raw-dir", "자료")[0] == 1
    assert run("diff", b, k, "--raw-dir", "data")[0] == 0

# ---------- 백업이 온전한가
def test_diff_rejects_same_folder(v, tmp_path):
    k = v/"보관/foo"; os.symlink(k, tmp_path/"link")
    for b in (k, tmp_path/"link"):
        c, o = run("diff", b, k, "--exact"); assert c == 2 and "같은 폴더" in o

def test_diff_rejects_empty_backup(tmp_path):
    (tmp_path/"a").mkdir(); (tmp_path/"b").mkdir()
    c, o = run("diff", tmp_path/"a", tmp_path/"b", "--exact"); assert c == 2 and "비었" in o

@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="권한을 막을 수 없음")
def test_diff_stops_on_unreadable(v, tmp_path):
    k = v/"보관/foo"; b = tmp_path/"bak"; shutil.copytree(k, b, symlinks=True)
    w(k/"priv/z.md", "z\n")
    for p, closed, opened in ((k/"priv", 0, 0o755), (k/"wiki/index.md", 0, 0o644)):
        p.chmod(closed)
        try: c, o = run("diff", b, k, "--exact")
        finally: p.chmod(opened)
        assert c == 2 and "읽지 못" in o and p.name in o

def test_diff_exact_checks_git(tmp_path):
    k, b = tmp_path/"k", tmp_path/"b"
    for d in (k, b): w(d/"wiki/a.md", "x\n")
    for sub in ("", "code/lib/"):
        w(k/(sub+".git/HEAD"), "ref: refs/heads/main\n"); w(k/(sub+".git/refs/heads/main"), "abc\n")
        c, o = run("diff", b, k, "--exact"); assert c == 1 and sub+".git" in o
        assert run("diff", b, k)[0] == 0
        shutil.copytree(k/(sub+".git"), b/(sub+".git")); assert run("diff", b, k, "--exact")[0] == 0
    w(k/".git/index", "status가 고친 것\n"); assert run("diff", b, k, "--exact")[0] == 0
    w(k/".git/refs/heads/main", "def\n"); assert run("diff", b, k, "--exact")[0] == 1

# ---------- 비밀값 가리기
@pytest.mark.parametrize("line, hidden", [
    ("token: tok9placeholder", "tok9"), ("PW: pw7placeholder", "pw7"), ("토큰 abc9placeholder", "abc9"),
    ("토큰은 abc9placeholder", "abc9"), ("ID/PW: lab / qq8placeholder", "qq8"), ("pwd=zz5placeholder", "zz5"),
    ("password:\n\nnext6placeholder", "next6"), ("## 비밀번호\n- next6placeholder", "next6"),
    ("https://e.org/d?a=1&access_token=url9placeholder&b=2", "url9"), ("https://lab:url9placeholder@e.org/d", "url9"),
    ("값 5 mA, https://e.org/d?sig=url9placeholder", "url9"), ("전류 5 mA, password: onlyletters", "onlyletters"),
    ("비밀번호 1,234,567", "1234567"), ("키는 ghp_0123456789abcdefghijABCDEFGHIJ012345", "ghp_0123"),
])
def test_lost_hides_more_secrets(tmp_path, line, hidden):
    k = tmp_path/"k"; w(k/"wiki/keep.md", "x\n"); w(k/"wiki/d.md", line + "\n\n전류 77 mA\n")
    c, o = run("lost", k, "wiki/d.md"); assert c == 1 and hidden not in o and "가림" in o and "77mA" in o, o

def test_lost_does_not_hide_measurements(tmp_path):
    k = tmp_path/"k"; w(k/"wiki/keep.md", "x\n")
    w(k/"wiki/d.md", "PW 100 ns 펄스\n\nmax token: 512, 4096 tokens\n\nhttps://e.org/d?page=2\n")
    o = run("lost", k, "wiki/d.md")[1]
    assert all(s in o for s in ("100ns", "512", "4096tokens", "?page=2")) and "가림" not in o, o

# ---------- 보관 폴더로 옮긴 뒤
@pytest.mark.parametrize("new", ["보관/foo", "보관/foo-2026"])
def test_links_after_move(tmp_path, new):
    v = tmp_path/"v"; k = v/"proj/foo"; b = tmp_path/"bak"
    w(k/"wiki/index.md", "[[proj/foo/wiki/a]] [m](../../../m.md) [[옛날부터 없음]] [a](a.md)\n"); w(k/"wiki/a.md", "x\n")
    w(v/"m.md", "[[proj/foo/wiki/index]] [i](proj/foo/wiki/index.md) [[상관없는 깨진 링크]]\n")
    shutil.copytree(k, b); (v/new).parent.mkdir(exist_ok=True); shutil.move(k, v/new)
    if new.count("/") == 1: w(v/new/"wiki/deep/c.md", "[x](gone.md)\n")
    a = ("links", v, new, "--backup", b, "--from", "proj/foo")
    c, o = run(*a); assert c == 1
    bad, before = o.split("전부터 있던 문제")
    for s in ("index.md → proj/foo/wiki/a", "m.md → proj/foo/wiki/index\n", "m.md → proj/foo/wiki/index.md", "gone.md"): assert s in bad, o
    assert "옛날부터 없음" in before and "옛날부터 없음" not in bad and "상관없는" not in o
    (v/new/"wiki/deep/c.md").unlink(); w(v/new/"wiki/index.md", f"[[{new}/wiki/a]] [[옛날부터 없음]]\n"); w(v/"m.md", f"[[{new}/wiki/index]]\n")
    assert run(*a)[0] == 0

def test_links_from_catches_relative_link_out(tmp_path):
    v = tmp_path/"v"; k = v/"a/b/foo"; b = tmp_path/"bak"
    w(k/"wiki/i.md", "[m](../../../../m.md)\n"); w(v/"m.md", "x\n"); shutil.copytree(k, b)
    (v/"arch").mkdir(); shutil.move(k, v/"arch/foo")
    c, o = run("links", v, "arch/foo", "--backup", b, "--from", "a/b/foo"); assert c == 1 and "../../../../m.md" in o.split("전부터")[0]
    assert run("links", v, "arch/foo", "--from", "a/b/foo")[0] == 2
