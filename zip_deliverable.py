"""Detect and finish a task's explicitly requested ZIP deliverable."""

import re
import shlex
from dataclasses import dataclass
from pathlib import PurePosixPath

import extras

COUNT_WORDS = dict(zip(
    "one two three four five six seven eight nine ten".split(), range(1, 11)
))
EXACT_LIST = re.compile(
    r"\b(?:containing|with|contains) exactly (?:these |the following )?"
    r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten) files\b",
    re.I,
)
MEMBER_HEADING = re.compile(
    r"^\s*(?:\*\*)?(?:\d+[.)]|[-*])\s*(?:\*\*)?`"
    r"([\w][\w. -]*\.[A-Za-z\d]{1,6})`",
    re.M,
)


@dataclass(frozen=True)
class ZipDeliverable:
    target: str
    members: tuple[str, ...]

    def command(self, pack=False, isolate_invalid=False):
        args = ["python3", f"{extras.REMOTE}/package_output.py"]
        if pack:
            args.append("--pack")
        if isolate_invalid:
            args.append("--isolate-invalid")
        return shlex.join([*args, self.target, *self.members])


def detect(instruction, workdir):
    """Use paths and any exact file list from the instructions, for any task."""
    targets = [
        path for path in extras.expected_files(instruction, workdir)
        if PurePosixPath(path).name.lower() == "submission.zip"
        and extras.OUT_DIR.search(path)
        and ".." not in PurePosixPath(path).parts
    ]
    if len(targets) != 1:
        return None
    members = ()
    for match in EXACT_LIST.finditer(instruction):
        if "submission.zip" not in instruction[max(0, match.start() - 120):match.start()]:
            continue
        count = COUNT_WORDS.get(match[1].lower()) or int(match[1])
        if 1 <= count <= 30:
            names = MEMBER_HEADING.findall(instruction, match.end())
            if len(names) >= count and len(set(names[:count])) == count:
                members = tuple(names[:count])
            break
    return ZipDeliverable(targets[0], members)


async def verify_or_pack(session, delivery):
    result = await session.exec(delivery.command(), timeout_sec=60)
    if result["exit_code"] and delivery.members:
        result = await session.exec(delivery.command(pack=True), timeout_sec=90)
    if result["exit_code"]:
        return False, result["output"].strip()[-1200:]
    report = await extras.check_files(session, [delivery.target])
    result_ok = extras.file_status(report).get(delivery.target) == "OK"
    return result_ok, report
