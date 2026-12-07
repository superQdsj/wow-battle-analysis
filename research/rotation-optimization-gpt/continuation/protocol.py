"""Scenario declarations for continuation exploration and one-time validation."""
from experiment import SCENARIOS, Scenario

FIT = {
    "s118": Scenario(118),
    "s192": Scenario(192),
    "s280": Scenario(280),
    "d156": Scenario(156, 2),
    "d239h": Scenario(239, 2, profile="haste"),
    "p183": Scenario(183, 5),
    "w159": Scenario(159, events=(
        "adds,count=4,first=10,duration=14,cooldown=37"
        "/adds,count=1,first=26,duration=8,cooldown=37"
        "/invulnerable,first=33,duration=2,cooldown=37"
    )),
}
CONFIRM = {
    **FIT,
    "h56": Scenario(1500, hp=56_000_000),
    "p218m": Scenario(218, 7, profile="mastery"),
    "w226h": Scenario(226, profile="haste", events=(
        "adds,count=6,first=5,duration=15,cooldown=41"
        "/adds,count=1,first=25,duration=11,cooldown=41"
        "/invulnerable,first=38,duration=2.4,cooldown=41"
    )),
}
# No result from these scenarios is used in candidate choice.
FINAL = {
    "s144": Scenario(144),
    "s318": Scenario(318, profile="haste"),
    "h116": Scenario(2400, hp=116_000_000),
    "d211m": Scenario(211, 2, profile="mastery"),
    "d273": Scenario(273, 2),
    "p263": Scenario(263, 6),
    "w289h": Scenario(289, profile="haste", events=(
        "adds,count=2,first=13,duration=19,cooldown=53"
        "/adds,count=5,first=36,duration=12,cooldown=53"
        "/invulnerable,first=50,duration=2.8,cooldown=53"
    )),
}
SEEDS = (991750461, 1058913733, 1317711457, 1709841019)
SCENARIOS.update(CONFIRM | FINAL)
