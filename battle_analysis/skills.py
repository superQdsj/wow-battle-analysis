"""Reviewed player spell evidence policies shared by the defensive analysis.

Per-skill rules live in ``knowledge/defensive-skills.json``; this module keeps
only the cross-skill policies for linking casts to auras and classifying
WCL ``absorbed`` events.
"""

# Cast-to-aura linking: an aura application may follow its cast by up to
# DEFAULT_CAST_LINK_MS (50 ms before is tolerated); some take longer.
DEFAULT_CAST_LINK_MS = 500
CAST_LINK_MS = {1307578: 2200}
# Auras whose applications can carry the environment (-1) as source, e.g. Anti-Magic Zone:
# any party cast may be the origin.
ANY_SOURCE_AURAS = frozenset({145629})

DEFERRED_DAMAGE_EFFECTS = {1309786: 1309497}
# Percentage damage reductions logged by WoW Midnight as WCL ``absorbed`` events (not shield pools, ISS-012).
PERCENT_DR_ABSORBS = frozenset({386208, 206967})
DEFERRED_DAMAGE_ABSORBS = frozenset(DEFERRED_DAMAGE_EFFECTS.values())


def absorb_kind(ability_id):
    """Classify a WCL ``absorbed`` event as shield_absorb, percent_damage_reduction, or deferred_damage."""
    if ability_id in PERCENT_DR_ABSORBS:
        return 'percent_damage_reduction'
    if ability_id in DEFERRED_DAMAGE_ABSORBS:
        return 'deferred_damage'
    return 'shield_absorb'
