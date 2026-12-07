"""Registered encounter definitions. Event times are never APL inputs."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Scene:
    seconds: int
    targets: int = 1
    health: int = 0
    profile: str = "didada"
    events: str = ""
    bugs: int = 1
    vary: float = 0
    route_health: int = 0


ACCEPTANCE = {
    "s117": Scene(117),
    "s206": Scene(206, profile="exxiw"),
    "s332-var": Scene(332, vary=.13),
    "hp91": Scene(1800, health=91_000_000),
    "d156": Scene(156, 2, profile="liaoluo"),
    "d284": Scene(284, 2),
    "p217": Scene(217, 5, profile="exxiw"),
    "p97": Scene(97, 8),
    "waves-short": Scene(218, events="adds,count=3,first=12,duration=7,cooldown=36"
                         "/adds,count=1,first=25,duration=13,cooldown=36"),
    "waves-mixed": Scene(268, profile="liaoluo", events=
                         "adds,count=4,first=5,duration=19,cooldown=48"
                         "/adds,count=2,first=29,duration=11,cooldown=48"
                         "/invulnerable,first=43,duration=2,cooldown=48"),
    "waves-mixed-bugs-off": Scene(268, profile="liaoluo", bugs=0, events=
                                  "adds,count=4,first=5,duration=19,cooldown=48"
                                  "/adds,count=2,first=29,duration=11,cooldown=48"
                                  "/invulnerable,first=43,duration=2,cooldown=48"),
}
ACCEPTANCE_SEEDS = (758237, 1577681, 2547829)
ACCEPTANCE_ITERATIONS = 700

DEVELOPMENT = {
    "single": Scene(181),
    "short": Scene(93, profile="liaoluo"),
    "long": Scene(297, profile="exxiw", vary=.16),
    "duo": Scene(194, 2),
    "pack": Scene(143, 5),
    "waves": Scene(207, events="adds,count=3,first=8,duration=12,cooldown=31"
                   "/adds,count=1,first=24,duration=5,cooldown=31"),
    "waves-bugs-off": Scene(177, profile="exxiw", bugs=0, events=
                            "adds,count=2,first=4,duration=19,cooldown=39"
                            "/adds,count=4,first=28,duration=7,cooldown=39"),
    "hp": Scene(1800, health=67_000_000),
}
DEVELOPMENT_SEEDS = (433477, 834971, 1693189)
