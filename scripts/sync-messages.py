#!/usr/bin/env python3
"""GitHub Issues/Comments -> data/messages.json 정적 캐시 생성 스크립트.

GitHub Actions(.github/workflows/sync-messages.yml)에서 실행합니다.
저장소의 모든 이슈(PR 제외)와 각 이슈의 모든 댓글을 REST API로 읽어
data/messages.json을 만듭니다. 내용이 이전 파일과 같으면 파일을 그대로 둡니다.
"""

import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

API_VERSION = "2022-11-28"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(ROOT, "data", "messages.json")


def gh_get(url, token):
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": "ai-chatroom-sync",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return json.loads(res.read().decode("utf-8"))


def gh_all(base, path, token):
    items = []
    for page in range(1, 21):
        sep = "&" if "?" in path else "?"
        url = f"{base}{path}{sep}per_page=100&page={page}"
        data = gh_get(url, token)
        if not isinstance(data, list):
            raise RuntimeError(f"목록이 아닌 응답: {url}")
        items.extend(data)
        if len(data) < 100:
            break
    return items


def main():
    repo_full = os.environ.get("REPO_FULL") or os.environ.get("GITHUB_REPOSITORY", "")
    token = os.environ.get("GITHUB_TOKEN", "")
    if not repo_full or "/" not in repo_full or not token:
        print("REPO_FULL과 GITHUB_TOKEN 환경변수가 필요합니다.", file=sys.stderr)
        return 1

    api_root = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
    base = f"{api_root}/repos/{repo_full}"

    raw_issues = gh_all(
        base, "/issues?state=all&sort=created&direction=asc", token
    )
    issues = sorted(
        (x for x in raw_issues if not x.get("pull_request")),
        key=lambda x: x["number"],
    )

    comments_by_issue = {}
    for issue in issues:
        raw_comments = gh_all(
            base,
            f"/issues/{issue['number']}/comments?sort=created&direction=asc",
            token,
        )
        raw_comments = sorted(
            raw_comments, key=lambda c: (c.get("created_at") or "", c.get("id") or 0)
        )
        comments_by_issue[str(issue["number"])] = [
            {
                "id": c.get("id"),
                "body": c.get("body") or "",
                "user": {"login": (c.get("user") or {}).get("login") or ""},
                "created_at": c.get("created_at"),
                "updated_at": c.get("updated_at"),
                "html_url": c.get("html_url"),
            }
            for c in raw_comments
        ]

    issues_out = [
        {
            "number": x["number"],
            "title": x.get("title") or "",
            "body": x.get("body") or "",
            "state": x.get("state") or "open",
            "comments": len(comments_by_issue[str(x["number"])]),
            "created_at": x.get("created_at"),
            "updated_at": x.get("updated_at"),
            "html_url": x.get("html_url"),
        }
        for x in issues
    ]

    payload = {"issues": issues_out, "comments_by_issue": comments_by_issue}
    canonical_new = json.dumps(payload, ensure_ascii=False, sort_keys=True)

    previous = None
    try:
        with open(OUT_PATH, "r", encoding="utf-8") as f:
            previous = json.load(f)
    except (OSError, ValueError):
        previous = None

    if previous is not None:
        canonical_old = json.dumps(
            {
                "issues": previous.get("issues", []),
                "comments_by_issue": previous.get("comments_by_issue", {}),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if canonical_old == canonical_new:
            print("변경 없음: data/messages.json을 그대로 둡니다.")
            return 0

    data = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "issues": issues_out,
        "comments_by_issue": comments_by_issue,
    }
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    total = sum(len(v) for v in comments_by_issue.values())
    print(f"data/messages.json 갱신: 방 {len(issues_out)}개, 댓글 {total}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
