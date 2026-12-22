# SPDX-License-Identifier: GPL-3.0-only
"""Stand-in for the programs the system helper runs (nmcli, timedatectl, mount...)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from reifeos.helper.base import Completed, MissingProgramError


@dataclass
class Rule:
    prefix: tuple[str, ...]
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""
    missing: bool = False
    effect: Callable[[list[str]], None] | None = None


@dataclass
class FakeSystem:
    """Answers each command with the newest rule whose words it starts with.

    A command without a rule fails the test: the helper must not run anything unplanned.
    """

    rules: list[Rule] = field(default_factory=list)
    calls: list[list[str]] = field(default_factory=list)

    def on(
        self,
        *prefix: str,
        stdout: str = "",
        stderr: str = "",
        returncode: int = 0,
        missing: bool = False,
        effect: Callable[[list[str]], None] | None = None,
    ) -> "FakeSystem":
        self.rules.insert(0, Rule(prefix, returncode, stdout, stderr, missing, effect))
        return self

    def __call__(self, args: Sequence[str], timeout: float = 30.0) -> Completed:
        command = list(args)
        self.calls.append(command)
        for rule in self.rules:
            if tuple(command[: len(rule.prefix)]) == rule.prefix:
                if rule.missing:
                    raise MissingProgramError(f"{command[0]} fehlt auf diesem System.")
                if rule.effect is not None:
                    rule.effect(command)
                return Completed(rule.returncode, rule.stdout, rule.stderr)
        raise AssertionError(f"unexpected command {command}")

    def ran(self, *prefix: str) -> list[list[str]]:
        return [call for call in self.calls if tuple(call[: len(prefix)]) == prefix]
