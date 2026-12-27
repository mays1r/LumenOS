"""Attach history to a clean source archive, without checking out any files."""

import os
import subprocess
import tempfile
from pathlib import Path

ORIGIN = "https://github.com/mays1r/LumenOS.git"


def attach(folder):
    folder = folder.resolve()
    target = folder / ".git"
    if os.path.lexists(target):
        raise ValueError("В папке уже есть история Git.")
    if not (folder / "session/packages.txt").is_file():
        raise ValueError("Не найдена установка LumenOS.")
    # Keep the staging area outside the user's files, on the same filesystem.
    with tempfile.TemporaryDirectory(
        prefix=".lumen-history-", dir=folder.parent
    ) as tmp:
        repo = Path(tmp) / ".git"
        subprocess.run(
            [
                "git",
                "clone",
                "--no-local",
                "--no-checkout",
                "--no-tags",
                "--single-branch",
                "--branch",
                "main",
                "--",
                ORIGIN,
                tmp,
            ],
            check=True,
            timeout=300,
        )

        def git(*args, check=True):
            return subprocess.run(
                [
                    "git",
                    f"--git-dir={repo}",
                    f"--work-tree={folder}",
                    "-c",
                    "core.filemode=true",
                    "-c",
                    "core.hooksPath=/dev/null",
                    *args,
                ],
                cwd=folder,
                stdout=subprocess.PIPE,
                check=check,
                timeout=30,
            )

        # Compare against the nearest clean revision on main. read-tree without
        # -u populates only the temporary index. Never add or stash user files.
        revisions = git("rev-list", "--max-count=128", "--first-parent", "HEAD")
        for revision in revisions.stdout.decode("ascii").splitlines():
            git("read-tree", revision)
            changed = git(
                "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--", check=False
            )
            if changed.returncode == 1:
                continue
            changed.check_returncode()
            git("update-ref", "refs/heads/main", revision)
            extra = git(
                "ls-files", "--others", "--exclude-per-directory=.gitignore", "-z"
            )
            if extra.stdout or git("status", "--porcelain", "-z").stdout:
                break
            # Arch ships GNU mv. Refuse an intervening checkout, even an empty
            # .git directory, and move only the new metadata, never the tree.
            subprocess.run(["mv", "-Tn", "--", repo, target], check=True, timeout=30)
            if repo.exists():
                raise ValueError("Папка изменилась. Повтори проверку.")
            return revision
    raise ValueError(
        "Не найдено точного совпадения с недавней версией main. "
        "Проверь изменения и лишние файлы или скачай свежий архив в другую папку. "
        "Содержимое этой папки сохранено."
    )


if __name__ == "__main__":
    if os.geteuid() == 0 or os.getenv("LUMEN_LIVE") == "1":
        raise SystemExit("Подключи обновления в установленной системе без sudo.")
    try:
        print("Ищу исходную версию архива на GitHub…", flush=True)
        sha = attach(Path(__file__).resolve().parent)
        print(f"Подключена история main, версия {sha[:9]}.")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Не удалось подключить обновления. {error}") from None
