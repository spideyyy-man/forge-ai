"""Git operations."""
import json
import logging
import os
import shutil
import stat
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from pathlib import Path

from app.security.path_validator import PathValidator
from app.security.audit import AuditLogger

logger = logging.getLogger(__name__)

_REPARSE_ATTR = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)


def _is_link_or_reparse(path: Path) -> bool:
    """Return True if lexical path is a symlink or Windows reparse point/junction (no follow)."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if _REPARSE_ATTR and (getattr(st, "st_file_attributes", 0) & _REPARSE_ATTR):
        return True
    return False


def _remove_link_only(link_path: Path) -> None:
    """Remove only a symlink or Windows directory junction without touching its target."""
    try:
        link_path.unlink()
    except PermissionError:
        # On Windows, directory junctions/directory symlinks may require os.rmdir,
        # which removes only the reparse point and never deletes target contents.
        os.rmdir(link_path)


class GitOperations:
    """Git operations with security validation."""

    def __init__(self, path_validator: PathValidator, audit_logger: AuditLogger):
        self.validator = path_validator
        self.audit = audit_logger

    def _get_repo(self, repo_path: str):
        """Get a git.Repo object."""
        try:
            from git import Repo
            return Repo(repo_path)
        except ImportError:
            raise RuntimeError("Git was not found. Install it from https://git-scm.com, then restart the local agent.")
        except Exception as e:
            raise ValueError(f"Not a git repository: {repo_path} - {e}")

    def _safe_pathspecs(self, *paths: str) -> List[str]:
        """Pathspecs that keep protected files (.env, keys) out of diffs and commits."""
        excludes = [
            f":(exclude,icase,glob)**/{pattern}{suffix}"
            for pattern in self.validator.protected_patterns
            for suffix in ("", "/**")
        ]
        return ["--", *(paths or (".",)), *excludes]

    def _checkpoints_dir(self, repo) -> Path:
        d = Path(repo.git_dir) / "forge-checkpoints"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _find_checkpoint(self, repo, ref: str) -> Optional[Dict[str, Any]]:
        """Look up a FORGE checkpoint by checkpoint_id, full snapshot hash, or hash prefix."""
        ckpt_dir = Path(repo.git_dir) / "forge-checkpoints"
        if not ckpt_dir.exists() or not ref:
            return None
        needle = ref.strip()
        for meta_file in ckpt_dir.glob("*.json"):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            ckpt_id = str(meta.get("checkpoint_id", ""))
            snap = str(meta.get("snapshot_commit", ""))
            if needle == ckpt_id or needle == snap or (len(needle) >= 7 and snap.startswith(needle)):
                return meta
        return None

    async def list_checkpoints(self, repo_path: str, limit: int = 20, **kwargs) -> Dict[str, Any]:
        """List saved FORGE checkpoints (distinct from regular Git commits)."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            ckpt_dir = Path(repo.git_dir) / "forge-checkpoints"
            if not ckpt_dir.exists():
                return {"success": True, "checkpoints": []}
            items = []
            for meta_file in ckpt_dir.glob("*.json"):
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    items.append({
                        "checkpoint_id": str(meta.get("checkpoint_id", meta_file.stem)),
                        "hash": str(meta.get("snapshot_commit", ""))[:8],
                        "full_hash": str(meta.get("snapshot_commit", "")),
                        "message": str(meta.get("message", "FORGE Checkpoint")),
                        "created_at": meta.get("created_at"),
                        "branch": meta.get("branch"),
                    })
                except Exception:
                    continue
            items.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
            return {"success": True, "checkpoints": items[: max(1, min(limit, 50))]}
        except Exception as e:
            return {"success": False, "error": str(e), "checkpoints": []}

    async def status(self, repo_path: str, **kwargs) -> Dict[str, Any]:
        """Get git status."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            branch_name = "HEAD detached"
            try:
                if not repo.head.is_detached:
                    branch_name = str(repo.active_branch)
            except TypeError:
                branch_name = "unknown"

            staged_files = []
            try:
                if repo.head.is_valid():
                    staged_files = [item.a_path for item in repo.index.diff("HEAD")][:50]
            except Exception:
                pass

            return {
                "success": True,
                "branch": branch_name,
                "is_dirty": repo.is_dirty(),
                "untracked_files": repo.untracked_files[:50],
                "changed_files": [item.a_path for item in repo.index.diff(None)][:50],
                "staged_files": staged_files,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def diff(self, repo_path: str, staged: bool = False, file: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        """Get git diff."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            if file and (file.startswith("-") or self.validator.is_protected(file)):
                return {"success": False, "error": f"Protected file or invalid path: {file}"}
            options = ["--staged"] if staged else []
            diff_text = repo.git.diff(*options, *self._safe_pathspecs(*([file] if file else [])))
            return {"success": True, "diff": diff_text}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def log(self, repo_path: str, limit: int = 20, file: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        """Get git log."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            commits = []
            for commit in repo.iter_commits(max_count=limit, paths=file):
                commits.append({
                    "hash": commit.hexsha[:8],
                    "full_hash": commit.hexsha,
                    "message": commit.message.strip(),
                    "author": str(commit.author),
                    "date": commit.committed_datetime.isoformat(),
                })
            return {"success": True, "commits": commits}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def branch(self, repo_path: str, **kwargs) -> Dict[str, Any]:
        """List branches."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            current = "HEAD"
            try:
                if not repo.head.is_detached:
                    current = str(repo.active_branch)
            except TypeError:
                pass
            branches = [str(b) for b in repo.branches]
            return {"success": True, "current": current, "branches": branches}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def checkout(self, repo_path: str, branch_name: str, create: bool = False, **kwargs) -> Dict[str, Any]:
        """Checkout a branch."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            if branch_name.startswith("-"):
                return {"success": False, "error": f"Invalid branch name: {branch_name}"}
            if create:
                repo.git.checkout("-b", branch_name)
            else:
                repo.git.checkout(branch_name)
            self.audit.log("git_checkout", repo_path, True, {"branch": branch_name})
            return {"success": True, "branch": branch_name}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def commit(self, repo_path: str, message: str, files: Optional[List[str]] = None, **kwargs) -> Dict[str, Any]:
        """Create a git commit."""
        self.validator.validate(repo_path)
        try:
            repo = self._get_repo(repo_path)
            if files:
                if any(self.validator.is_protected(f) for f in files):
                    return {"success": False, "error": "Refusing to commit a protected file"}
                repo.index.add(files)
            else:
                repo.git.add("-A", *self._safe_pathspecs())
            commit = repo.index.commit(message)
            self.audit.log("git_commit", repo_path, True, {"hash": commit.hexsha[:8]})
            return {"success": True, "hash": commit.hexsha[:8], "message": message}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def init(self, repo_path: str, **kwargs) -> Dict[str, Any]:
        """Start Git history in a folder that has none, so edits can be checkpointed and undone."""
        root = self.validator.resolve_and_validate(repo_path, allow_nonexistent=False)
        if (root / ".git").exists():
            return {"success": True, "created": False}
        try:
            from git import Actor, InvalidGitRepositoryError, Repo
            try:
                outer = Repo(root, search_parent_directories=True)
            except InvalidGitRepositoryError:
                outer = None
            if outer is not None and outer.git.ls_files("--", str(root)):
                return {"success": False, "error": (
                    f"This folder already belongs to the Git repository at {outer.working_tree_dir}. "
                    "Use that folder as the project instead.")}
            repo = Repo.init(root)
            # An outer repository cannot snapshot an inner one that has no commit.
            forge = Actor("Forge", "forge@localhost")
            repo.index.commit("Start project history", author=forge, committer=forge)
            self.audit.log("git_init", str(root), True)
            return {"success": True, "created": True}
        except ImportError:
            return {"success": False, "error": "Git was not found. Install it from https://git-scm.com, then restart the local agent."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def create_checkpoint(self, repo_path: str, message: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        """Create a non-destructive checkpoint snapshot capturing HEAD, index, and worktree.

        Does NOT alter HEAD, the current branch, the real index, or the working tree.
        Captures pre-existing staged, unstaged, and non-ignored untracked files using
        a temporary Git index so a subsequent rollback can restore the exact pre-agent
        state without losing user work or polluting commit history.
        """
        canonical_repo = str(self.validator.resolve_and_validate(repo_path, allow_nonexistent=False))
        try:
            repo = self._get_repo(canonical_repo)
            msg = message or "[FORGE AI] Checkpoint"
            checkpoint_id = uuid.uuid4().hex[:12]

            head_sha = repo.head.commit.hexsha if repo.head.is_valid() else None
            # 1. Capture exact current staged index tree without mutating index.
            index_tree = repo.git.write_tree().strip()

            # 2. Capture complete working tree (staged + unstaged + untracked) in a temp index.
            real_index = Path(repo.git_dir) / "index"
            with tempfile.TemporaryDirectory(prefix="forge-git-ckpt-") as tmpdir:
                tmp_index = Path(tmpdir) / "index"
                if real_index.exists():
                    shutil.copy2(real_index, tmp_index)
                with repo.git.custom_environment(GIT_INDEX_FILE=str(tmp_index)):
                    repo.git.add("-A")
                    worktree_tree = repo.git.write_tree().strip()

            raw_paths = repo.git.ls_tree("-r", "--name-only", "-z", worktree_tree)
            worktree_paths = [p for p in raw_paths.split("\x00") if p]

            # 3. Pin snapshot commit under refs/forge/checkpoints/<id> (branch untouched).
            commit_args = [worktree_tree, "-m", msg]
            if head_sha:
                commit_args = [worktree_tree, "-p", head_sha, "-m", msg]
            # Forge's own identity: a fresh Git install has none, and commit-tree would refuse.
            with repo.git.custom_environment(
                GIT_AUTHOR_NAME="Forge", GIT_AUTHOR_EMAIL="forge@localhost",
                GIT_COMMITTER_NAME="Forge", GIT_COMMITTER_EMAIL="forge@localhost",
            ):
                snapshot_commit = repo.git.commit_tree(*commit_args).strip()
            repo.git.update_ref(f"refs/forge/checkpoints/{checkpoint_id}", snapshot_commit)

            meta = {
                "checkpoint_id": checkpoint_id,
                "snapshot_commit": snapshot_commit,
                "head_sha": head_sha,
                "index_tree": index_tree,
                "worktree_tree": worktree_tree,
                "worktree_paths": worktree_paths,
                "message": msg,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            meta_path = self._checkpoints_dir(repo) / f"{checkpoint_id}.json"
            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

            self.audit.log("git_create_checkpoint", canonical_repo, True, {
                "checkpoint_id": checkpoint_id,
                "snapshot": snapshot_commit[:8],
            })
            return {
                "success": True,
                "created": True,
                "checkpoint_id": checkpoint_id,
                "hash": snapshot_commit[:8],
                "full_hash": snapshot_commit,
                "message": msg,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def rollback(self, repo_path: str, ref: str, **kwargs) -> Dict[str, Any]:
        """Restore the working tree and index to a FORGE checkpoint without destroying
        pre-existing staged, unstaged, or untracked user work.

        If ``ref`` is a FORGE checkpoint (ID or snapshot hash), restores the exact
        working tree and staged index from that snapshot and removes only files
        created after the checkpoint.

        If ``ref`` is an arbitrary non-checkpoint Git ref, refuses when the working
        tree has uncommitted or untracked changes to prevent destroying user work.
        """
        canonical_repo = str(self.validator.resolve_and_validate(repo_path, allow_nonexistent=False))
        try:
            repo = self._get_repo(canonical_repo)
            worktree_root = Path(repo.working_tree_dir).resolve()
            meta = self._find_checkpoint(repo, ref)

            if meta is not None:
                # A rollback also undoes the user's own later work, so snapshot it first.
                safety = await self.create_checkpoint(canonical_repo, f"[FORGE AI] Before rollback to {ref}")
                if not safety.get("success"):
                    return {"success": False, "error": f"Nothing changed: could not snapshot the current files first ({safety.get('error')})"}
                worktree_tree = meta["worktree_tree"]
                index_tree = meta["index_tree"]
                saved_paths = set(meta.get("worktree_paths", []))

                # Identify all current non-ignored tracked + untracked files.
                tracked_raw = repo.git.ls_files("-z")
                untracked_raw = repo.git.ls_files("--others", "--exclude-standard", "-z")
                current_paths = {
                    p for p in (tracked_raw.split("\x00") + untracked_raw.split("\x00")) if p
                }

                # Remove only files/links introduced after the checkpoint.
                # Inspect lexical paths with lstat BEFORE any resolution so a new symlink
                # or junction pointing to an existing in-repo directory only unlinks the
                # link itself and NEVER deletes the target directory or its contents.
                added_after = current_paths - saved_paths
                removed_recorded: set[str] = set()
                for rel in sorted(added_after, reverse=True):
                    rel_parts = Path(rel).parts
                    if not rel_parts or ".." in rel_parts or Path(rel).is_absolute():
                        continue

                    # Walk lexical components from worktree_root down to the leaf without following links.
                    cur = worktree_root
                    handled_link = False
                    for idx, part in enumerate(rel_parts):
                        cur = cur / part
                        if _is_link_or_reparse(cur):
                            link_rel = "/".join(rel_parts[: idx + 1])
                            # Ensure the link's parent is lexically & canonically inside worktree_root.
                            parent_resolved = cur.parent.resolve()
                            if parent_resolved == worktree_root or worktree_root in parent_resolved.parents:
                                if link_rel not in saved_paths:
                                    _remove_link_only(cur)
                                    removed_recorded.add(link_rel)
                            handled_link = True
                            break

                    if handled_link:
                        continue

                    lexical_target = worktree_root / rel
                    # Validate parent containment canonically without resolving the leaf itself.
                    parent_resolved = lexical_target.parent.resolve()
                    if parent_resolved != worktree_root and worktree_root not in parent_resolved.parents:
                        continue

                    try:
                        st = os.lstat(lexical_target)
                    except FileNotFoundError:
                        continue

                    if stat.S_ISDIR(st.st_mode):
                        # Git lists a directory only when it is another repository. The snapshot
                        # holds just a pointer to it, so deleting it could never be undone.
                        if (lexical_target / ".git").exists():
                            continue
                        shutil.rmtree(lexical_target)
                    else:
                        lexical_target.unlink()
                    removed_recorded.add(rel)

                    # Prune empty real parent directories created after checkpoint (never follow links).
                    parent = lexical_target.parent
                    while parent != worktree_root and parent.exists() and not _is_link_or_reparse(parent):
                        try:
                            parent.rmdir()
                        except OSError:
                            break
                        parent = parent.parent

                # Restore exact working tree bytes (staged + unstaged + untracked) using temp index.
                with tempfile.TemporaryDirectory(prefix="forge-git-rb-") as tmpdir:
                    tmp_index = Path(tmpdir) / "index"
                    with repo.git.custom_environment(GIT_INDEX_FILE=str(tmp_index)):
                        repo.git.read_tree(worktree_tree)
                        if saved_paths:
                            repo.git.checkout_index("-a", "-f")

                # Restore exact staged index state without touching working tree.
                repo.git.read_tree(index_tree)

                self.audit.log("git_rollback", canonical_repo, True, {
                    "ref": ref,
                    "checkpoint_id": meta["checkpoint_id"],
                    "removed_files": len(removed_recorded),
                })
                return {
                    "success": True,
                    "repo_path": canonical_repo,
                    "rolled_back_to": meta["checkpoint_id"],
                    "undo_checkpoint_id": safety["checkpoint_id"],
                    "removed_files": sorted(removed_recorded),
                }

            # Non-checkpoint ref: refuse if uncommitted or untracked changes exist.
            if repo.is_dirty(untracked_files=True):
                self.audit.log("git_rollback", canonical_repo, False, {
                    "ref": ref,
                    "reason": "dirty_working_tree",
                })
                return {
                    "success": False,
                    "error": (
                        "Refusing rollback to non-checkpoint ref while working tree has "
                        "uncommitted or untracked changes. Roll back to a FORGE checkpoint "
                        "to preserve pre-existing user work."
                    ),
                }

            if ref.startswith("-"):
                return {"success": False, "error": f"Invalid ref: {ref}"}
            repo.git.reset("--hard", ref)
            self.audit.log("git_rollback", canonical_repo, True, {"ref": ref})
            return {"success": True, "repo_path": canonical_repo, "rolled_back_to": ref}
        except Exception as e:
            return {"success": False, "error": str(e)}
