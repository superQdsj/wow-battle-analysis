"""Manually reviewed spell rules for the two Golden Serpent samples."""
# An aura interval is timing evidence. Only a matching absorbed event measures its absorption.
AURAS = {
    48792: ('冰封之韧','个人减伤'), 48707: ('反魔法护罩','个人护盾'),
    55233: ('吸血鬼之血','生命上限／受疗增益'), 1264407: ('Dance of Midnight','天赋减伤'),
    145629: ('反魔法领域','团队减伤'), 23920: ('法术反射','个人减伤'),
    118038: ('剑在人在','个人减伤'), 97463: ('集结呐喊','团队生命上限'),
    498: ('圣佑术','个人减伤'), 642: ('圣盾术','免疫'),
    108271: ('星界转移','个人减伤'), 381755: ('Primordial Bond','生命上限增益'),
    1966: ('佯攻','个人减伤'), 31224: ('暗影斗篷','抗法术'), 5277: ('闪避','仅时间重叠'),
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
