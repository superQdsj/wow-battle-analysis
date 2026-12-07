"""Independent Phase 8.7 holdout registered before development."""
from scenarios import Scene

# Phase 8.7 final registration. Never imported into search or used to choose a candidate.
HOLDOUT = {
    "brief": Scene(103, profile="exxiw"),
    "single-var": Scene(257, profile="liaoluo", vary=.17),
    "hp103": Scene(1900, health=103_000_000),
    "duo-short": Scene(132, 2),
    "duo-long": Scene(311, 2, profile="exxiw"),
    "sustained": Scene(236, 4, profile="liaoluo"),
    "wide": Scene(154, 7),
    "waves-sudden": Scene(191, events=
                          "adds,count=3,count_range=1,first=13,duration=8,duration_stddev=1.5,cooldown=34"
                          "/adds,count=1,first=27,duration=12,cooldown=34"),
    "waves-long": Scene(283, profile="exxiw", events=
                        "adds,count=4,first=14,duration=25,cooldown=56"
                        "/adds,count=2,first=31,duration=17,cooldown=56"
                        "/invulnerable,first=50,duration=3,cooldown=56"),
    "waves-long-bugs-off": Scene(283, profile="exxiw", bugs=0, events=
                                 "adds,count=4,first=14,duration=25,cooldown=56"
                                 "/adds,count=2,first=31,duration=17,cooldown=56"
                                 "/invulnerable,first=50,duration=3,cooldown=56"),
}
HOLDOUT_SEEDS = (3296771, 4990897, 7685077, 9811751)
HOLDOUT_ITERATIONS = 1250
