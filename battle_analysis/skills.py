"""Reviewed player spell rules and evidence policies.

The attribution tables (auras, cast-to-aura and cast-to-heal links, recovery and
support IDs) are combined into one immutable ``SkillConfig``. ``BASE`` is the
configuration of ``main.py`` and the research reproductions; pipelines that use
reviewed additions build their own with ``BASE.extend(...)`` (the dungeon
pipelines read theirs from ``knowledge/dungeon-skills.json``). Nothing in this
module is mutated at run time.
"""
from dataclasses import dataclass, field
from types import MappingProxyType
# An aura interval is timing evidence. Only a matching absorbed event measures its absorption.
AURAS = {
    48792: ('冰封之韧','个人减伤'), 48707: ('反魔法护罩','个人护盾'),
    55233: ('吸血鬼之血','生命上限／受疗增益'), 1264407: ('Dance of Midnight','天赋减伤'),
    145629: ('反魔法领域','团队减伤'), 23920: ('法术反射','个人减伤'),
    118038: ('剑在人在','个人减伤'), 97463: ('集结呐喊','团队生命上限'),
    498: ('圣佑术','个人减伤'), 642: ('圣盾术','免疫'),
    108271: ('星界转移','个人减伤'), 381755: ('Primordial Bond','生命上限增益'),
    # 5277 Evasion: base attribute is physical dodge (0 dodges observed on non-melee boss abilities);
    # Phase 20/22 observed conditional ~20% median magic AoE reduction in sampled pulls, but talent
    # provenance (e.g. Elusiveness) is unconfirmed without CombatantInfo (ISS-010 / ISS-018).
    1966: ('佯攻','个人减伤'), 31224: ('暗影斗篷','抗法术'), 5277: ('闪避','物理闪避／样本见条件减伤（来源待证实）'),
    386237: ('Fade to Nothing','天赋减伤'), 31884: ('复仇之怒','治疗爆发'),
    31821: ('光环掌握','团队技能，仅见施法者 Buff'), 6940: ('牺牲祝福','外部转伤'),
    432496: ('神圣壁垒','护盾 Buff'), 1307578: ('Soulcoil Barrier','护盾 Buff'),
    1295132: ('Liquid Luster','全能药剂'), 49039: ('巫妖之躯','仅时间重叠'),
}

# If cause cannot be assigned to a unique application, leave cast attribution empty.
CAST_TO_AURA = {
    48792:48792, 48707:48707, 55233:55233, 51052:145629, 23920:23920,
    118038:118038, 97462:97463, 498:498, 642:642, 108271:108271,
    198103:381755, 1966:1966, 31224:31224, 5277:5277, 31884:31884,
    31821:31821, 6940:6940, 432459:432496, 1291894:1307578, 1295132:1295132,
    49039:49039,
}
CAST_TO_HEAL = {49998:45470, 1295247:1295247, 19750:19750, 82326:82326,
                85673:85673, 20473:25914}
# 31616 Nature's Guardian is a passive reactive heal triggered only AFTER surviving a drop below 35% HP;
# it cannot prevent a single-hit lethal strike exceeding max HP (ISS-007).
RECOVERY = {45470:'灵界打击', 1295247:'治疗药水', 31616:'自然守护者', 202147:'复苏之风'}
# Existing supporting records retained for coverage without guessing their exact trigger.
SUPPORT = {195181,77535,207203,391519,391527,434034,379017,1295147,1287955,
           432607,1245369,157128,1241866,1239002,1277443,414019,1267220,385391,
           206967,81256,11327,53563,53652,432502,441590,433722,1305921}
# Additions made only after first running sample 2 against the original mapping.
REVIEWED_AURAS = {386208:('防御姿态','个人减伤'), 1255200:('Unstable Felheart Crystal','外部护盾')}
REVIEWED_CAST_TO_AURA = {386208:386208, 1254339:1255200}
REVIEWED_CAST_TO_HEAL = {48743:48743, 202168:202166, 633:633}
REVIEWED_RECOVERY = {48743:'死亡契约', 202166:'乘胜追击', 633:'圣疗术'}

# Role and display policy previously embedded in the report generator.
ROLE_ORDER = {'Blood':0, 'Protection':0, 'Arms':1, 'Elemental':2, 'Subtlety':3,
              'Arcane':3, 'Holy':4, 'Restoration':4}
HEALER_SPECS = {'Holy', 'Restoration'}
HEAL_CASTS_REQUIRE_TARGET = {19750, 82326, 85673, 20473, 633, 8936, 18562}
HEAL_CASTS_EXCLUDE_TICKS = {8936}
DETAIL_ONLY_AURAS = {432496,1307578,1255200,1295132,49039}
HEALER_SPOTLIGHT_CASTS = {6940,432459,1291894,1254339,633,391528,740}
# Emit these callouts for non-healers only when the cross-spec rules are enabled.
SUPPORT_CASTS = {6940,432459}
SPOTLIGHT_ABSORBS = {48707,432607,1307578,1255200,386208,235450,1309497,209388,229976,740}
DEFERRED_DAMAGE_EFFECTS = {1309786:1309497}
# Percentage damage reductions logged by WoW Midnight as WCL ``absorbed`` events (not shield pools, ISS-012).
PERCENT_DR_ABSORBS = frozenset({386208, 206967})
DEFERRED_DAMAGE_ABSORBS = frozenset(DEFERRED_DAMAGE_EFFECTS.values())
ABSORB_LABELS = {
    1309497: '延后结算',
    386208: '百分比减伤(日志记为吸收)',
    206967: '百分比减伤(日志记为吸收)',
}


def absorb_kind(ability_id):
    """Classify a WCL ``absorbed`` event as shield_absorb, percent_damage_reduction, or deferred_damage."""
    if ability_id in PERCENT_DR_ABSORBS:
        return 'percent_damage_reduction'
    if ability_id in DEFERRED_DAMAGE_ABSORBS:
        return 'deferred_damage'
    return 'shield_absorb'

CROSS_SPEC_AURAS = {
    31850: ('炽热防御者','个人减伤'), 389539: ('Sentinel','个人减伤／生命上限'),
    235450: ('棱光屏障','个人护盾'), 55342: ('镜像在场','仅时间重叠'),
    342246: ('操控时间','时间重叠／可回溯生命'), 414658: ('寒冰之寒','个人减伤'),
    22812: ('树皮术','个人减伤'), 5487: ('熊形态','形态增益'),
    391528: ('万灵之召','治疗施法窗口'), 740: ('宁静','引导／自身护盾'),
    449336: ('Merely a Setback','屏障附加效果持续'),
}
CROSS_SPEC_CAST_TO_AURA = {
    31850:31850, 389539:389539, 235450:235450, 55342:55342,
    342245:342246, 414658:414658, 22812:22812, 5487:5487,
    391528:391528, 740:740, 774:774, 155777:155777, 8936:8936,
    33763:33763, 48438:48438,
}
CROSS_SPEC_CAST_TO_HEAL = {8936:8936, 18562:18562, 342247:1219545}
CROSS_SPEC_RECOVERY = {1219545:'操控时间回溯'}
CROSS_SPEC_SUPPORT = {132403,188370,1309793,209388,229976,1309497,
                      774,155777,8936,33763,48438}
# Tick-to-aura correlation supplies time evidence, never a direct cast attribution.
PERIODIC_HEAL_AURAS = {774:774, 155777:155777, 8936:8936, 33763:33763, 48438:48438}
STACK_AURAS = {389539}
# Some healing IDs are observable without a unique originating cast.
CROSS_SPEC_EFFECTS = {157982:'宁静治疗记录（可有多个来源）', 33778:'生命绽放绽放',
                      469704:'Tempered in Battle 生命转移'}

ADDITIONAL_AURAS = {
    86659: ('远古列王守卫', '个人减伤'),
    102342: ('铁木树皮', '外部减伤'),
}
ADDITIONAL_SUPPORT_CASTS = {102342}

# Cast-to-aura linking: an aura application may follow its cast by up to
# DEFAULT_CAST_LINK_MS (50 ms before is tolerated); some take longer.
DEFAULT_CAST_LINK_MS = 500
CAST_LINK_MS = {1307578: 2200}
# Auras whose applications can carry the environment (-1) as source, e.g. Anti-Magic Zone:
# any party cast may be the origin.
ANY_SOURCE_AURAS = {145629}

ROGUE_DEFENSES = {1966: '佯攻', 31224: '暗影斗篷', 5277: '闪避'}
HEALER_AURAS = {31884: '翼', 31821: '光'}
ITEM_ABSORBS = {1307578: 'Soulcoil Barrier', 1255200: 'Unstable Felheart Crystal'}
ITEM_CASTS = {1291894, 1254339}



def _frozen(mapping):
    return MappingProxyType(dict(mapping))


@dataclass(frozen=True)
class SkillConfig:
    """Immutable attribution tables passed explicitly to the analysis modules."""
    auras: MappingProxyType
    cast_to_aura: MappingProxyType
    cast_to_heal: MappingProxyType
    recovery: MappingProxyType
    support: frozenset
    stack_auras: frozenset = field(default_factory=frozenset)
    # Aura ID → WCL school bitmask it protects against (1 physical, 2 holy, 4 fire,
    # 8 nature, 16 frost, 32 shadow, 64 arcane). Unlisted auras are not school-limited.
    school_limits: MappingProxyType = field(default_factory=dict)
    # Damage abilities whose logged school is not the school of the damage they carry
    # (e.g. Blessing of Sacrifice transfers): never judged by school.
    inherited_school_abilities: frozenset = field(default_factory=frozenset)
    cast_link_ms: MappingProxyType = field(default_factory=dict)
    any_source_auras: frozenset = field(default_factory=frozenset)

    def __post_init__(self):
        for name in ('auras', 'cast_to_aura', 'cast_to_heal', 'recovery', 'school_limits', 'cast_link_ms'):
            object.__setattr__(self, name, _frozen(getattr(self, name)))
        for name in ('support', 'stack_auras', 'inherited_school_abilities', 'any_source_auras'):
            object.__setattr__(self, name, frozenset(getattr(self, name)))

    @property
    def watched_auras(self):
        """Aura IDs whose intervals count as coverage evidence."""
        return self.auras.keys() | self.support

    def school_mismatch(self, aura, ability, schools):
        """True when ``aura`` protects only other schools than the damage ``ability``'s.

        ``schools`` maps ability IDs to WCL school bitmasks (``events.Pull.schools``).
        Unknown schools and inherited-school abilities are never a mismatch.
        """
        limit = self.school_limits.get(aura)
        if limit is None or ability in self.inherited_school_abilities:
            return False
        school = schools.get(ability)
        return bool(school) and not school & limit

    def extend(self, *, auras=None, cast_to_aura=None, cast_to_heal=None, recovery=None, support=(),
               school_limits=None, inherited_school_abilities=(), cast_link_ms=None, any_source_auras=()):
        """Return a new configuration with reviewed additions; this one is unchanged."""
        return SkillConfig(auras={**self.auras, **(auras or {})},
                           cast_to_aura={**self.cast_to_aura, **(cast_to_aura or {})},
                           cast_to_heal={**self.cast_to_heal, **(cast_to_heal or {})},
                           recovery={**self.recovery, **(recovery or {})},
                           support=self.support | set(support), stack_auras=self.stack_auras,
                           school_limits={**self.school_limits, **(school_limits or {})},
                           inherited_school_abilities=self.inherited_school_abilities | set(inherited_school_abilities),
                           cast_link_ms={**self.cast_link_ms, **(cast_link_ms or {})},
                           any_source_auras=self.any_source_auras | set(any_source_auras))

    @classmethod
    def from_json(cls, base, additions):
        """Extend ``base`` with a JSON object of attribution additions and cast-link policies."""
        ints = lambda mapping: {int(key): value for key, value in (mapping or {}).items()}
        return base.extend(auras={key: tuple(value) for key, value in ints(additions.get('auras')).items()},
                           cast_to_aura=ints(additions.get('castToAura')),
                           cast_to_heal=ints(additions.get('castToHeal')),
                           recovery=ints(additions.get('recovery')),
                           support=additions.get('support', ()),
                           school_limits=ints(additions.get('schoolLimits')),
                           inherited_school_abilities=additions.get('inheritedSchoolAbilities', ()),
                           cast_link_ms=ints(additions.get('castLinkMs')),
                           any_source_auras=additions.get('anySourceAuras', ()))


BASE = SkillConfig(
    auras=AURAS | CROSS_SPEC_AURAS | ADDITIONAL_AURAS | REVIEWED_AURAS,
    cast_to_aura=CAST_TO_AURA | CROSS_SPEC_CAST_TO_AURA | {aid: aid for aid in ADDITIONAL_AURAS} | REVIEWED_CAST_TO_AURA,
    cast_to_heal=CAST_TO_HEAL | CROSS_SPEC_CAST_TO_HEAL | REVIEWED_CAST_TO_HEAL,
    recovery=RECOVERY | CROSS_SPEC_RECOVERY | REVIEWED_RECOVERY,
    support=SUPPORT | CROSS_SPEC_SUPPORT,
    stack_auras=STACK_AURAS,
    cast_link_ms=CAST_LINK_MS,
    any_source_auras=ANY_SOURCE_AURAS,
)
# Read-only views of BASE under the historical names (aggregator, skill_review, Phase 18 scripts).
AURAS, CAST_TO_AURA, CAST_TO_HEAL, RECOVERY = BASE.auras, BASE.cast_to_aura, BASE.cast_to_heal, BASE.recovery
SUPPORT = BASE.support
