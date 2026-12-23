# wikiend

끝난 LLM Wiki를 최종 결과와 판단 근거만 보이게 줄여서 보관하는 Claude Code 스킬.

페이지를 남길 것, 옮기고 뺄 것, 뺄 것으로 나눠 보여 주고, 누가 왜 정했는지 묻는다. 승인하면 백업한 뒤 정리하고, 사라진 숫자와 출처, 깨진 링크를 검사한다.

## 설치

이 폴더를 `~/.claude/skills/wikiend`에 두고 `/wikiend <위키 폴더>`로 부른다. Python 3.9 이상이면 되고 따로 깔 것은 없다.

경로를 매번 묻지 않게 하려면 `local.md`를 만든다.

```markdown
- 보관: `~/notes/archive/`, 백업: `~/backup/<위키>-<날짜>/`, 뺀 파일: `~/.Trash/<위키> <날짜>/`
- 링크 방식, 건드리면 안 되는 폴더, 닫으면 안 되는 위키
```

## 시험

`python3 -m pytest tests` (pytest 필요). `scripts/check.py`만 시험한다.

## 라이선스

MIT
