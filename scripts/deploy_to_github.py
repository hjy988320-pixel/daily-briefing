"""Pure-Python Git-less automated deployment to GitHub Pages, Actions, and Secrets."""

from __future__ import annotations

import argparse
import base64
import logging
import re
import sys
import time
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"

BASE_REQUIRED_KEYS = (
    "GITHUB_TOKEN",
    "GITHUB_REPO_NAME",
    "GEMINI_API_KEY",
    "GMAIL_USER",
)

ALL_ENV_KEYS = (
    "GITHUB_TOKEN",
    "GITHUB_REPO_NAME",
    "GEMINI_API_KEY",
    "GMAIL_USER",
    "GMAIL_APP_PASSWORD",
    "RESEND_API_KEY",
    "RECIPIENT_EMAIL",
)

SECRET_ENV_KEYS = (
    "GEMINI_API_KEY",
    "GMAIL_USER",
    "GMAIL_APP_PASSWORD",
    "RESEND_API_KEY",
    "RECIPIENT_EMAIL",
)

EXCLUDED_DIR_NAMES = frozenset({
    ".git",
    ".pytest_cache",
    "__pycache__",
    "output",
    "archives",
    ".venv",
    "venv",
})

EXCLUDED_FILE_NAMES = frozenset({
    ".deploy.env",
    ".env",
    ".DS_Store",
    "Thumbs.db",
})

EXCLUDED_SUFFIXES = (".env", ".pyc", ".pyo")

CLEAN_MANIFEST_BYTES = b"[]\n"
CLEAN_HISTORY_BYTES = b'{\n  "seen_news": [],\n  "learned_vocab": []\n}\n'


def _strip_matching_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1].strip()
    return value


def parse_deploy_env(env_path: Path) -> dict[str, str]:
    """Parse and validate `.deploy.env`, handling UTF-8 BOM from Windows Notepad."""
    if not env_path.exists():
        raise FileNotFoundError(f"未找到配置文件：{env_path}")

    raw_text = env_path.read_text(encoding="utf-8-sig")
    parsed: dict[str, str] = {}

    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            raise ValueError(f"配置文件第 {line_no} 行格式无效（缺少 '='）：{raw_line}")
        key, raw_val = stripped.split("=", 1)
        clean_key = key.strip()
        clean_val = _strip_matching_quotes(raw_val.strip())
        parsed[clean_key] = clean_val

    if not parsed.get("GITHUB_REPO_NAME"):
        parsed["GITHUB_REPO_NAME"] = "daily-briefing"

    if parsed.get("GMAIL_APP_PASSWORD"):
        parsed["GMAIL_APP_PASSWORD"] = re.sub(r"\s+", "", parsed["GMAIL_APP_PASSWORD"])

    missing = [k for k in BASE_REQUIRED_KEYS if not parsed.get(k)]
    if not parsed.get("GMAIL_APP_PASSWORD") and not parsed.get("RESEND_API_KEY"):
        missing.append("GMAIL_APP_PASSWORD(或RESEND_API_KEY)")
    if missing:
        raise ValueError(
            "以下配置项尚未填写：" + "、".join(missing) + "。请填写并保存后重试。"
        )

    repo_name = parsed["GITHUB_REPO_NAME"]
    if not re.fullmatch(r"[A-Za-z0-9._-]+", repo_name):
        raise ValueError(
            f"GITHUB_REPO_NAME 仅支持字母、数字、点、下划线和短横线，当前为：{repo_name}"
        )

    gmail_user = parsed["GMAIL_USER"]
    if "@" not in gmail_user:
        raise ValueError(f"GMAIL_USER 邮箱格式无效：{gmail_user}")

    return {k: parsed.get(k, "") for k in ALL_ENV_KEYS if parsed.get(k)}


def _should_exclude_path(rel_parts: tuple[str, ...], file_name: str) -> bool:
    if any(part in EXCLUDED_DIR_NAMES for part in rel_parts[:-1]):
        return True
    if len(rel_parts) >= 2 and rel_parts[:2] == ("docs", "reports"):
        return True
    if file_name in EXCLUDED_FILE_NAMES:
        return True
    lower_name = file_name.lower()
    if any(lower_name.endswith(sfx) for sfx in EXCLUDED_SUFFIXES):
        return True
    return False


def collect_project_files(project_root: Path) -> dict[str, bytes]:
    """Collect uploadable project files using POSIX relative paths and sanitized state."""
    root = project_root.resolve()
    files: dict[str, bytes] = {}

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel_path = path.relative_to(root)
        rel_parts = rel_path.parts
        if _should_exclude_path(rel_parts, path.name):
            continue

        posix_key = rel_path.as_posix()
        if posix_key == "docs/manifest.json":
            files[posix_key] = CLEAN_MANIFEST_BYTES
        elif posix_key == "data/history.json":
            files[posix_key] = CLEAN_HISTORY_BYTES
        else:
            files[posix_key] = path.read_bytes()

    for key in files:
        if key == ".deploy.env" or key.lower().endswith(".env"):
            raise AssertionError(f"安全检查拦截：禁止上传敏感文件 {key}")

    return files


def encrypt_github_secret(public_key_b64: str, secret_value: str) -> str:
    """Encrypt a GitHub Actions secret value using PyNaCl SealedBox."""
    from nacl import encoding as nacl_encoding
    from nacl import public as nacl_public

    public_key = nacl_public.PublicKey(
        public_key_b64.encode("utf-8"),
        nacl_encoding.Base64Encoder(),
    )
    sealed_box = nacl_public.SealedBox(public_key)
    encrypted = sealed_box.encrypt(secret_value.encode("utf-8"))
    return base64.b64encode(encrypted).decode("utf-8")


class GitHubDeployer:
    """REST client for creating, uploading, configuring, and triggering the repo."""

    def __init__(self, token: str, timeout: int = 30) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "daily-briefing-deployer",
            }
        )

    def _request(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        allow_statuses: tuple[int, ...] = (),
    ) -> requests.Response:
        url = f"{GITHUB_API_BASE}{path}"
        resp = self.session.request(
            method=method,
            url=url,
            json=json_body,
            timeout=self.timeout,
        )
        if resp.status_code in allow_statuses or 200 <= resp.status_code < 300:
            return resp
        if resp.status_code == 401:
            raise RuntimeError(
                "GitHub Token 无效或已过期（HTTP 401），请重新生成包含 repo 和 workflow 权限的 Token。"
            )
        detail = resp.text[:400]
        if resp.status_code in (403, 404, 422) and "workflow" in path.lower():
            raise RuntimeError(
                f"GitHub API {method} {path} 失败（HTTP {resp.status_code}）。"
                "请确认 GITHUB_TOKEN 已勾选 repo 与 workflow 权限。响应：" + detail
            )
        raise RuntimeError(
            f"GitHub API {method} {path} 失败（HTTP {resp.status_code}）：{detail}"
        )

    def get_owner(self) -> str:
        resp = self._request("GET", "/user")
        login = resp.json().get("login", "").strip()
        if not login:
            raise RuntimeError("无法从 GitHub /user 响应中获取用户名。")
        return login

    def ensure_public_repo(self, owner: str, repo: str) -> str:
        resp = self._request("GET", f"/repos/{owner}/{repo}", allow_statuses=(404,))
        if resp.status_code == 404:
            logger.info("Creating public repository %s/%s...", owner, repo)
            create_resp = self._request(
                "POST",
                "/user/repos",
                json_body={
                    "name": repo,
                    "description": "Daily Personal Briefing Automation",
                    "private": False,
                    "auto_init": True,
                },
            )
            return create_resp.json().get("default_branch") or "main"

        repo_data = resp.json()
        if repo_data.get("private") is True:
            logger.info("Setting %s/%s visibility to public for GitHub Pages...", owner, repo)
            self._request("PATCH", f"/repos/{owner}/{repo}", json_body={"private": False})
        return repo_data.get("default_branch") or "main"

    def _wait_for_branch_sha(self, owner: str, repo: str, branch: str) -> str:
        ref_path = f"/repos/{owner}/{repo}/git/ref/heads/{branch}"
        for attempt in range(6):
            resp = self._request("GET", ref_path, allow_statuses=(404, 409))
            if resp.status_code == 200:
                sha = resp.json().get("object", {}).get("sha", "")
                if sha:
                    return sha
            if attempt < 5:
                time.sleep(1.5)

        logger.info("Repository branch %s is empty; bootstrapping initial file...", branch)
        self._request(
            "PUT",
            f"/repos/{owner}/{repo}/contents/.nojekyll",
            json_body={
                "message": "chore: initialize repository",
                "content": "",
                "branch": branch,
            },
        )
        ref_resp = self._request("GET", ref_path)
        return ref_resp.json()["object"]["sha"]

    def upload_project_tree(
        self,
        owner: str,
        repo: str,
        branch: str,
        files: dict[str, bytes],
    ) -> str:
        head_sha = self._wait_for_branch_sha(owner, repo, branch)
        tree_entries: list[dict[str, str]] = []

        logger.info("Uploading %d files via GitHub Git Data API...", len(files))
        for posix_path, raw_bytes in files.items():
            blob_resp = self._request(
                "POST",
                f"/repos/{owner}/{repo}/git/blobs",
                json_body={
                    "content": base64.b64encode(raw_bytes).decode("ascii"),
                    "encoding": "base64",
                },
            )
            tree_entries.append(
                {
                    "path": posix_path,
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob_resp.json()["sha"],
                }
            )

        try:
            tree_resp = self._request(
                "POST",
                f"/repos/{owner}/{repo}/git/trees",
                json_body={"tree": tree_entries},
            )
            commit_resp = self._request(
                "POST",
                f"/repos/{owner}/{repo}/git/commits",
                json_body={
                    "message": "chore: initial automated deployment of daily-briefing",
                    "tree": tree_resp.json()["sha"],
                    "parents": [head_sha],
                },
            )
            commit_sha = commit_resp.json()["sha"]
            self._request(
                "PATCH",
                f"/repos/{owner}/{repo}/git/refs/heads/{branch}",
                json_body={"sha": commit_sha, "force": True},
            )
            return commit_sha
        except RuntimeError as exc:
            msg = str(exc)
            if "403" in msg or "404" in msg or "workflow" in msg.lower():
                raise RuntimeError(
                    f"{msg}\n提示：上传 .github/workflows/daily_briefing.yml 时需要 GITHUB_TOKEN 勾选 repo 与 workflow 两项权限。"
                ) from exc
            raise

    def configure_actions_and_pages(self, owner: str, repo: str, branch: str) -> None:
        perm_resp = self._request(
            "PUT",
            f"/repos/{owner}/{repo}/actions/permissions/workflow",
            json_body={
                "default_workflow_permissions": "write",
                "can_approve_pull_request_reviews": False,
            },
            allow_statuses=(403, 404),
        )
        if perm_resp.status_code not in (200, 204):
            logger.info("Skipping org-restricted workflow permission toggle (status %s).", perm_resp.status_code)

        pages_resp = self._request("GET", f"/repos/{owner}/{repo}/pages", allow_statuses=(404,))
        payload = {"source": {"branch": branch, "path": "/docs"}}
        if pages_resp.status_code == 404:
            self._request(
                "POST",
                f"/repos/{owner}/{repo}/pages",
                json_body=payload,
                allow_statuses=(409,),
            )
        else:
            self._request("PUT", f"/repos/{owner}/{repo}/pages", json_body=payload)

    def upload_secrets(self, owner: str, repo: str, secrets: dict[str, str]) -> None:
        key_resp = self._request("GET", f"/repos/{owner}/{repo}/actions/secrets/public-key")
        key_data = key_resp.json()
        key_id = key_data["key_id"]
        public_key = key_data["key"]

        for name in SECRET_ENV_KEYS:
            secret_val = secrets.get(name, "").strip()
            if not secret_val:
                continue
            encrypted = encrypt_github_secret(public_key, secret_val)
            self._request(
                "PUT",
                f"/repos/{owner}/{repo}/actions/secrets/{name}",
                json_body={"encrypted_value": encrypted, "key_id": key_id},
            )
            logger.info("Uploaded encrypted Actions secret: %s", name)

    def trigger_workflow(self, owner: str, repo: str, branch: str) -> None:
        workflow_file = "daily_briefing.yml"
        found = False
        for attempt in range(8):
            wf_resp = self._request("GET", f"/repos/{owner}/{repo}/actions/workflows")
            workflows = wf_resp.json().get("workflows", [])
            if any(wf.get("path", "").endswith(workflow_file) for wf in workflows):
                found = True
                break
            if attempt < 7:
                time.sleep(2.0)

        if not found:
            raise RuntimeError(
                f"未在 {owner}/{repo} 中索引到 {workflow_file}，请检查 .github/workflows/ 是否上传成功。"
            )

        self._request(
            "PUT",
            f"/repos/{owner}/{repo}/actions/workflows/{workflow_file}/disable",
            allow_statuses=(403, 404),
        )
        time.sleep(2.0)
        self._request(
            "PUT",
            f"/repos/{owner}/{repo}/actions/workflows/{workflow_file}/enable",
            allow_statuses=(403, 404),
        )
        self._request(
            "POST",
            f"/repos/{owner}/{repo}/actions/workflows/{workflow_file}/dispatches",
            json_body={"ref": branch},
        )

    def _fetch_failed_job_excerpt(self, owner: str, repo: str, run_id: int) -> str:
        jobs_resp = self._request(
            "GET",
            f"/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
            allow_statuses=(403, 404),
        )
        if jobs_resp.status_code != 200:
            return ""
        jobs = jobs_resp.json().get("jobs", [])
        failed_job = next(
            (j for j in jobs if j.get("conclusion") not in (None, "success", "skipped")),
            jobs[0] if jobs else None,
        )
        if not failed_job:
            return ""
        failed_steps = [
            s.get("name", "")
            for s in failed_job.get("steps", [])
            if s.get("conclusion") not in (None, "success", "skipped")
        ]
        step_info = f"失败步骤: {', '.join(failed_steps)}\n" if failed_steps else ""
        log_resp = self._request(
            "GET",
            f"/repos/{owner}/{repo}/actions/jobs/{failed_job['id']}/logs",
            allow_statuses=(200, 302, 403, 404),
        )
        if log_resp.status_code != 200 or not log_resp.text:
            return step_info.strip()
        tail_lines = log_resp.text.splitlines()[-35:]
        return step_info + "\n".join(tail_lines)

    def wait_for_workflow_and_pages(
        self,
        owner: str,
        repo: str,
        pages_url: str,
        timeout_seconds: int = 330,
    ) -> dict[str, str]:
        """Poll the triggered workflow_dispatch run and check Pages HTTP 200."""
        time.sleep(5.0)
        deadline = time.monotonic() + timeout_seconds
        target_run: dict[str, Any] | None = None

        while time.monotonic() < deadline:
            runs_resp = self._request(
                "GET",
                f"/repos/{owner}/{repo}/actions/runs?event=workflow_dispatch&per_page=1",
            )
            runs = runs_resp.json().get("workflow_runs", [])
            if runs:
                target_run = runs[0]
                status = target_run.get("status", "")
                conclusion = target_run.get("conclusion")
                logger.info(
                    "Actions run #%s status=%s conclusion=%s",
                    target_run.get("run_number"),
                    status,
                    conclusion,
                )
                if status == "completed":
                    break
            else:
                logger.info("Waiting for GitHub Actions workflow run to register...")
            time.sleep(10.0)

        if not target_run or target_run.get("status") != "completed":
            raise TimeoutError(
                f"等待 GitHub Actions 运行超时（{timeout_seconds}s），请在 Actions 页面查看进度。"
            )

        conclusion = str(target_run.get("conclusion") or "unknown")
        run_url = str(target_run.get("html_url") or "")
        if conclusion != "success":
            excerpt = self._fetch_failed_job_excerpt(owner, repo, int(target_run["id"]))
            raise RuntimeError(
                f"GitHub Actions 运行失败（conclusion={conclusion}）：{run_url}\n{excerpt}"
            )

        pages_status = "deploying"
        for _ in range(12):
            try:
                page_resp = requests.get(pages_url, timeout=10)
                if page_resp.status_code == 200:
                    pages_status = "live"
                    break
            except Exception:
                pass
            time.sleep(5.0)

        return {
            "run_url": run_url,
            "conclusion": conclusion,
            "pages_status": pages_status,
        }


def _wipe_env_file(env_path: Path) -> None:
    if env_path.exists():
        env_path.write_text("", encoding="utf-8")
        env_path.unlink()


def compute_pages_url(owner: str, repo: str) -> str:
    owner_lower = owner.lower()
    if repo.lower() == f"{owner_lower}.github.io":
        return f"https://{owner_lower}.github.io/"
    return f"https://{owner_lower}.github.io/{repo}/"


def deploy(
    project_root: Path,
    env_path: Path | None = None,
    keep_env: bool = False,
    wait: bool = False,
) -> dict[str, str]:
    """Execute full automated GitHub deployment and delete `.deploy.env` on success."""
    target_env = env_path or (project_root / ".deploy.env")
    config = parse_deploy_env(target_env)
    files = collect_project_files(project_root)

    deployer = GitHubDeployer(config["GITHUB_TOKEN"])
    owner = deployer.get_owner()
    repo = config["GITHUB_REPO_NAME"]
    branch = deployer.ensure_public_repo(owner, repo)
    commit_sha = deployer.upload_project_tree(owner, repo, branch, files)
    deployer.configure_actions_and_pages(owner, repo, branch)
    deployer.upload_secrets(owner, repo, config)
    deployer.trigger_workflow(owner, repo, branch)

    pages_url = compute_pages_url(owner, repo)
    wait_info: dict[str, str] = {}
    if wait:
        wait_info = deployer.wait_for_workflow_and_pages(owner, repo, pages_url)

    if not keep_env:
        _wipe_env_file(target_env)

    result = {
        "owner": owner,
        "repo": repo,
        "branch": branch,
        "commit_sha": commit_sha,
        "repo_url": f"https://github.com/{owner}/{repo}",
        "actions_url": f"https://github.com/{owner}/{repo}/actions",
        "pages_url": pages_url,
    }
    result.update(wait_info)
    return result


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    parser = argparse.ArgumentParser(description="每日专属晨报 — GitHub 一键自动部署工具")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="指定本地 .deploy.env 路径（默认项目根目录/.deploy.env）",
    )
    parser.add_argument(
        "--keep-env",
        action="store_true",
        help="部署成功后保留 .deploy.env（默认自动清理销毁）",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="仅校验 .deploy.env 格式与待上传文件清单，不发起网络请求",
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="触发首次工作流后等待运行完成并校验 GitHub Pages 可访问后再销毁 .deploy.env",
    )
    args = parser.parse_args(argv)

    project_root = Path(__file__).resolve().parent.parent
    env_path = args.env_file or (project_root / ".deploy.env")

    try:
        if args.check_only:
            cfg = parse_deploy_env(env_path)
            files = collect_project_files(project_root)
            print(
                f"CHECK OK: repo={cfg['GITHUB_REPO_NAME']}, "
                f"gmail={cfg['GMAIL_USER']}, files={len(files)}"
            )
            return 0

        result = deploy(
            project_root,
            env_path=env_path,
            keep_env=args.keep_env,
            wait=args.wait,
        )
        print("部署成功！云端配置已完成：")
        print(f"  GitHub 仓库:  {result['repo_url']}")
        print(f"  Actions 运行: {result.get('run_url') or result['actions_url']}")
        print(f"  晨报网页地址: {result['pages_url']}")
        if result.get("pages_status"):
            print(f"  网页上线状态: {result['pages_status']}")
        print(f"  最新提交 SHA: {result['commit_sha'][:10]}")
        if not args.keep_env:
            print("  安全清理:     已自动销毁本地 .deploy.env 明文密钥文件。")
        return 0
    except Exception as exc:
        logger.error("部署失败：%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
