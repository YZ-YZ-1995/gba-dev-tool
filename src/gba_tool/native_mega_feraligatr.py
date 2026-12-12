"""Use native Mega confirmation and party flags for battle-only Mega profiles."""
import hashlib
import json
from pathlib import Path
import struct
from types import SimpleNamespace

from . import dragonize, native_champions_mega as mega, native_weight_modifiers
from .adapters import decode_text,encode_text
from .dragonize import _allocate_best
from .item_addition import ITEM_TABLE, ITEM_STRIDE, item_layout
from .item_numbering import MOVED, current_id, is_compact, legacy_id
from .rom import GBA_BASE, RomError
from .rom_profiles import VERIFIED_SHA256
from .species_addition import SOURCE_COUNT, TABLES
from .validation import rom_proof
from .wind_abilities import _assemble, _call, _jump


SPECIES, STONE, ABILITY = 160, 697, dragonize.ABILITY
BASE_STATS = bytes((85,105,100,78,79,83,11,11))
MEGA_STATS = bytes((85,160,125,78,89,93,11,16))
WEIGHT = 1088
EVOLUTION = struct.pack('<4H',0xFB,STONE,SPECIES,0)
MONS, INDEXES, MEGA = 0x02024084,0x0202406E,0x0203F014
ABILITIES, ACTIVE = 0x0203F000,0x02024064
PLAYER, ENEMY = 0x020244EC,0x02024744
GET_DATA, GET_SIDE, MEMCPY = 0x0806A519,0x080A6A31,0x082E93D5
TRANSFORMED = 0x00200000
HOOKS = {'target':0x1D6AC90,'commit':0x1D5BAF6,'arrive':0x4C9B0,'level':0x1D5AFA6,'weight':0x1D5E32A}
BEFORE = {key:bytes.fromhex(raw) for key,raw in (
    ('target','f0b50400032087b0'),('commit','582303216343fe52144b'),('arrive','020e444829301018'),
    ('level','2b4a137f013313772ee0'),('weight','012104002800e7f7c4fb'))}
PARTS = ('party','member','stats','apply','projected','profile','target','commit','arrive','level','weight')
MAGIC = b'FERAMEG1'
DIRECTORY = struct.Struct(f'<{len(PARTS)}I')
MEGANIUM, MEGANIUM_STONE, MEGANIUM_ABILITY = 154,799,383
MEGANIUM_BASE = bytes((80,82,100,80,83,100,12,12))
MEGANIUM_STATS = bytes((80,92,115,80,143,115,12,23))
MEGANIUM_WEIGHT = 2010
MEGANIUM_EVOLUTION = struct.pack('<4H',0xFB,MEGANIUM_STONE,MEGANIUM,0)
MEGANIUM_TEXT = '让大竺葵在战斗中超级进化，沿用原有外观。'
PARTS_V2 = (*PARTS,'find','meganium_text')
MAGIC_V2 = b'FERAMEG2'
DIRECTORY_V2 = struct.Struct(f'<{len(PARTS_V2)}I')
PROFILE = struct.Struct('<4H8s')
BATCH_PROFILES = (
    {'species':583,'stone':798,'ability':381,'weight':600,'name':'龙头地鼠',
     'key':'excadrill_text','base':bytes((110,135,60,88,50,65,4,8)),
     'stats':bytes((110,165,100,103,65,65,4,8))},
    {'species':553,'stone':797,'ability':104,'weight':1803,'name':'炎武王',
     'key':'emboar_text','base':bytes((110,123,65,65,100,65,10,1)),
     'stats':bytes((110,148,75,75,110,110,10,1))},
    {'species':657,'stone':796,'ability':385,'weight':1800,'name':'麻麻鳗鱼王',
     'key':'eelektross_text','base':bytes((85,115,80,50,105,80,13,13)),
     'stats':bytes((85,145,80,80,135,90,13,13))},
)
PARTS_V3 = (*PARTS_V2,*(profile['key'] for profile in BATCH_PROFILES))
MAGIC_V3 = b'FERAMEG3'
DIRECTORY_V3 = struct.Struct(f'<{len(PARTS_V3)}I')
EXTRA_PROFILES = (
    {'species':662,'stone':795,'ability':151,'weight':696,'name':'水晶灯火灵',
     'key':'chandelure_text','base':bytes((60,55,90,80,145,90,7,10)),
     'stats':bytes((60,75,110,90,175,110,7,10))},
    {'species':598,'stone':794,'ability':260,'weight':2305,'name':'蜈蚣王',
     'key':'scolipede_text','base':bytes((60,100,89,112,55,69,6,3)),
     'stats':bytes((60,140,149,62,75,99,6,3))},
    {'species':708,'stone':1177,'stone_name':'妖火红狐石','ability':26,'weight':390,'name':'妖火红狐',
     'key':'delphox_text','base':bytes((75,69,72,104,114,100,10,14)),
     'stats':bytes((75,69,72,134,159,125,10,14))},
    {'species':705,'stone':1176,'stone_name':'布里卡隆石','ability':171,'weight':900,'name':'布里卡隆',
     'key':'chesnaught_text','base':bytes((88,107,122,64,74,75,12,1)),
     'stats':bytes((88,137,172,44,74,115,12,1))},
    {'species':149,'stone':1180,'stone_name':'快龙进化石','ability':136,'weight':2900,'name':'快龙',
     'key':'dragonite_text','base':bytes((91,134,95,80,100,100,16,2)),
     'stats':bytes((91,124,115,100,145,125,16,2))},
    {'species':821,'stone':1184,'stone_name':'具甲武者石','ability':181,'weight':1480,'name':'具甲武者',
     'key':'golisopod_text','base':bytes((75,125,140,40,60,90,6,11)),
     'stats':bytes((75,150,175,40,70,120,6,8))},
)
PARTS_V4 = (*PARTS_V3,'profile_extra',*(profile['key'] for profile in EXTRA_PROFILES))
MAGIC_V4 = b'FERAMEG4'
DIRECTORY_V4 = struct.Struct(f'<{len(PARTS_V4)}I')
NEXT_PROFILES = (
    {'species':1292,'stone':1185,'stone_name':'戟脊龙进化石','ability':345,'weight':3150,'name':'戟脊龙',
     'key':'baxcalibur_text','base':bytes((115,145,92,87,75,86,16,15)),
     'stats':bytes((115,175,117,87,105,101,16,15)),
     'entry_index':92,'entry_key':'baxcalibur','national_dex':998,
     'entry_sha256':'b06142b4011feab9b48fa8ba64b42e08070a7a0e6750f5687f64231399ae181d',
     'ordinary_record':bytes.fromhex('73915c574b56100f0aff0c00000000007f2832050e0a424100032200'),
     'ordinary_abilities':struct.pack('<3H',345,345,115)},
    {'species':1001,'stone':1179,'stone_name':'花叶蒂进化石','ability':187,'weight':1008,'name':'永恒之花',
     'key':'floette_text','base':bytes((74,65,67,92,125,128,23,23)),
     'stats':bytes((74,85,87,102,155,148,23,23))},
    {'species':740,'stone':793,'ability':126,'weight':698,'name':'乌贼王',
     'key':'malamar_text','base':bytes((86,92,88,73,68,75,17,14)),
     'stats':bytes((86,102,88,88,98,120,17,14))},
    {'species':451,'stone':792,'ability':126,'weight':500,'name':'姆克鹰',
     'key':'staraptor_text','base':bytes((85,120,70,100,50,60,0,2)),
     'stats':bytes((85,140,100,110,60,90,1,2))},
)
PARTS_V5 = (*PARTS_V4,'profile_next','directory',*(profile['key'] for profile in NEXT_PROFILES))
MAGIC_V5 = b'FERAMEG5'
DIRECTORY_V5 = struct.Struct(f'<{len(PARTS_V5)}I')
CHAMPIONS_PROFILES = (
    {'species':711,'stone':1178,'stone_name':'甲贺忍蛙石','ability':80,'weight':400,'name':'甲贺忍蛙',
     'key':'greninja_text','base':bytes((72,95,67,122,103,71,11,17)),
     'stats':bytes((72,125,77,142,133,81,11,17))},
)
PARTS_V6 = (*PARTS_V5,'greninja_text','protean','protean_switch','protean_text')
MAGIC_V6 = b'FERAMEG6'
DIRECTORY_V6 = struct.Struct(f'<{len(PARTS_V6)}I')
REGULATION_PROFILES = (
    {'species':227,'stone':791,'ability':340,'weight':404,'name':'盔甲鸟',
     'key':'skarmory_text','base':bytes((65,80,140,70,40,70,8,2)),
     'stats':bytes((65,140,110,110,40,100,8,2))},
    {'species':121,'stone':790,'ability':37,'weight':800,'name':'宝石海星',
     'key':'starmie_text','base':bytes((60,75,85,115,100,85,11,14)),
     'stats':bytes((60,100,105,120,130,105,11,14))},
    {'species':742,'stone':789,'ability':181,'weight':1000,'name':'龟足巨铠',
     'key':'barbaracle_text','base':bytes((72,105,115,68,54,86,5,11)),
     'stats':bytes((72,140,130,88,64,106,5,1))},
    {'species':676,'stone':788,'ability':229,'weight':3300,'name':'泥偶巨人',
     'key':'golurk_text','base':bytes((89,124,80,55,55,80,4,7)),
     'stats':bytes((89,159,105,55,70,105,4,7))},
)
PARTS_V7 = (*PARTS_V6,*(profile['key'] for profile in REGULATION_PROFILES))
MAGIC_V7 = b'FERAMEG7'
DIRECTORY_V7 = struct.Struct(f'<{len(PARTS_V7)}I')
ROSTER_PROFILES = (
    {'species':411,'stone':787,'ability':26,'weight':80,'name':'风铃铃',
     'key':'chimecho_text','base':bytes((75,50,80,65,95,90,14,14)),
     'stats':bytes((75,50,110,65,135,120,14,8))},
    {'species':754,'stone':786,'ability':99,'weight':250,'name':'摔角鹰人',
     'key':'hawlucha_text','base':bytes((78,92,75,118,74,63,1,2)),
     'stats':bytes((78,137,100,118,74,93,1,2))},
    {'species':793,'stone':785,'ability':89,'weight':2528,'name':'好胜毛蟹',
     'key':'crabominable_text','base':bytes((97,132,77,43,62,67,1,15)),
     'stats':bytes((97,157,122,33,62,107,1,15))},
    {'species':833,'stone':784,'ability':201,'weight':2405,'name':'老翁龙',
     'key':'drampa_text','base':bytes((78,60,85,36,135,91,0,16)),
     'stats':bytes((78,85,110,36,160,116,0,16))},
    {'species':1171,'stone':783,'ability':4,'weight':990,'name':'列阵兵',
     'key':'falinks_text','base':bytes((65,100,100,75,70,60,1,1)),
     'stats':bytes((65,135,135,100,70,65,1,1))},
    {'species':744,'stone':782,'ability':144,'weight':1003,'name':'毒藻龙',
     'key':'dragalge_text','base':bytes((65,75,90,44,97,123,3,16)),
     'stats':bytes((65,85,105,44,132,163,3,16))},
    {'species':1264,'stone':781,'ability':91,'weight':450,'name':'晶光花',
     'key':'glimmora_text','base':bytes((83,55,90,86,130,81,5,3)),
     'stats':bytes((83,90,105,101,150,96,5,3)),
     'entry_index':64,'entry_key':'glimmora','national_dex':970,
     'entry_sha256':'0f3e2c625ed6ddbf4cda1797a485a5dac80b2e0a6a263961de1750b7ecf350e7',
     'ordinary_record':bytes.fromhex('53375a568251050319b80002000000007f1e32030a0a424100032200'),
     'ordinary_abilities':struct.pack('<3H',369,369,212)},
    {'species':721,'aliases':(999,),'stone':780,'ability':386,'weight':933,'name':'火炎狮',
     'key':'pyroar_text','base':bytes((86,68,72,106,109,66,10,0)),
     'stats':bytes((86,88,92,126,129,86,10,0))},
)
PARTS_V8 = (*PARTS_V7,'profile_more','pyroar_alias',*(profile['key'] for profile in ROSTER_PROFILES))
MAGIC_V8 = b'FERAMEG8'
DIRECTORY_V8 = struct.Struct(f'<{len(PARTS_V8)}I')
LATEST_PROFILES = (
    {'species':1246,'stone':778,'ability':384,'weight':220,'name':'狠辣椒',
     'key':'scovillain_text','base':bytes((65,108,65,75,108,65,12,10)),
     'stats':bytes((65,138,85,75,138,85,12,10)),
     'entry_index':46,'entry_key':'scovillain','national_dex':952,
     'entry_sha256':'f0a88e65c0a8dff7b064db3ed59b704d409faac238f543f0fc82445d0a89cdd0',
     'ordinary_record':bytes.fromhex('416c414b6c410c0a4baa0800000000007f1432000707424100032200'),
     'ordinary_abilities':struct.pack('<3H',34,15,141)},
    {'species':36,'stone':777,'ability':156,'weight':423,'name':'皮可西',
     'key':'clefable_text','base':bytes((95,70,73,60,95,90,23,23)),
     'stats':bytes((95,80,93,70,135,110,23,2))},
    {'species':71,'stone':776,'ability':215,'weight':1255,'name':'大食花',
     'key':'victreebel_text','base':bytes((80,105,65,70,100,70,12,3)),
     'stats':bytes((80,125,85,70,135,95,12,3))},
    {'species':531,'stone':775,'ability':117,'weight':296,'name':'雪妖女',
     'key':'froslass_text','base':bytes((70,80,70,110,80,70,15,7)),
     'stats':bytes((70,80,70,120,140,100,15,7))},
    {'species':613,'stone':774,'ability':22,'weight':310,'name':'头巾混混',
     'key':'scrafty_text','base':bytes((65,90,115,58,45,115,17,1)),
     'stats':bytes((65,130,135,68,55,135,17,1))},
    {'species':731,'aliases':(964,),'stone':773,'ability':36,'weight':101,'name':'超能妙喵',
     'key':'meowstic_text','base':bytes((74,48,76,104,83,81,14,14)),
     'stats':bytes((74,48,76,124,143,101,14,14))},
    {'species':26,'stone':1174,'stone_name':'雷丘进化石X','ability':164,'weight':380,'name':'雷丘',
     'key':'raichu_x_text','form_label':'X','base':bytes((60,90,55,110,90,80,13,13)),
     'stats':bytes((60,135,95,110,90,95,13,13))},
    {'species':26,'stone':1175,'stone_name':'雷丘进化石Y','ability':99,'weight':260,'name':'雷丘',
     'key':'raichu_y_text','form_label':'Y','base':bytes((60,90,55,110,90,80,13,13)),
     'stats':bytes((60,100,55,130,160,80,13,13))},
)
PARTS_V9 = (*PARTS_V8,'profile_latest','find_legacy','alias_families',
            *(profile['key'] for profile in LATEST_PROFILES))
MAGIC_V9 = b'FERAMEG9'
DIRECTORY_V9 = struct.Struct(f'<{len(PARTS_V9)}I')
PYROAR_SITE=0x1D6AD6C
PYROAR_BEFORE=bytes.fromhex('1fd1988886421cd1')
PYROAR_FD_SITE=0x1D6AD7C
PYROAR_FD_BEFORE=bytes.fromhex('f7d0')
PYROAR_FD_AFTER=bytes.fromhex('f6d0')
PROTEAN_STATE=0x14E
PROTEAN_TEXT='每次出场仅一次，{换行}出招前变为招式的属性。'
PROTEAN_HOOKS={'protean':0x1D54F1C,'protean_switch':0x4C974}
PROTEAN_BEFORE={'protean':bytes.fromhex('2078039a4300d15a'),
                'protean_switch':bytes.fromhex('3078011c79430919')}
PROTEAN_WINDOWS=((0x1D54E90,0x1D54FA0),(0x4C974,0x4C98C),
                 (0x1D4B1D4,0x1D4B224),(0x1D4B250,0x1D4B27C))
REVERT_SITE=0x1D0018E
REVERT_BEFORE=bytes.fromhex('0184204b00f00bf80098038cb34205d0')
REVERT_AFTER=bytes.fromhex('b14205d001841f4b00f009f80098c046')
RULES = {
    'src/data/pokemon/species_info/gen_3_families.h':'d170eba0c1aa2ed8d4c613868b4734b05fb85bd0288c7539c98968f7637bcd7e',
    'src/data/pokemon/species_info/gen_8_families.h':'eba507ea0e8d3f5101266335384bff7818dd3223bef0c909d36b25220910b798',
    'src/data/pokemon/species_info/gen_2_families.h':'96a6ca09868a7e63f581fc85582af44b4cdf4e1dbbfc96f911f2f0ba8aa0fc9c',
    'src/data/pokemon/form_change_tables.h':'5eb4f849b1d9668e905338ddf2c2b6e1e21e56da9c9717676efb75ee05d48ee2',
    'src/data/pokemon/species_info/gen_5_families.h':'d4d8412de615d6cc957256c6d3074bef590eee636d99ccee3259d131a89232ad',
    'src/data/pokemon/species_info/gen_6_families.h':'c3fa6a32b8b56f4aee9c597d5e580fc2fa7c5d01136be39743dd6b85db380d3c',
    'src/data/pokemon/species_info/gen_1_families.h':'17a6eaa188036905ecb88b2aeb69d27a46dd035bb33ed4de8b81a02bcc411f1e',
    'src/data/pokemon/species_info/gen_7_families.h':'7787ed38063fef3b363b3a24a937e32132db2ad21c529fbcf469b9e5708ff96f',
    'src/data/pokemon/species_info/gen_4_families.h':'3b6b6c30d7b1aa12e0576fc530e37b3885131fd601fcd9e4353ca19c1b0e3cae',
    'src/data/pokemon/species_info/gen_9_families.h':'652cb3d1bbf2968d2e91a8ff7cad7274b15ac8fce3708efc3158c261b23217c1',
    'src/battle_script_commands.c':'9579fa769ca54d9851f819d7c45d665179ac2cb6fc6a93ad58fa69a7cf583bc7',
    'src/battle_move_resolution.c':'cc0a6af0c37621759fa633ab131e82c608ed032b52b1b5be25daa63dda1eb9de',
}
NATIVE = ((0x1D5BA22,0x1D5BA78),(0x1D5B904,0x1D5B914),(0x1D5E318,0x1D5E38C),
          (0x1D0014C,0x1D001AC),(0xA6A30,0xA6A44),(0x2E93D4,0x2E9430),
          (0x1F03AB8,0x1F03CF2),(0x1D6AC90,0x1D6ADBC),(0x1D6ADD4,0x1D6AE78),
          (0x1D5BACE,0x1D5BB18),(0x1D5BB38,0x1D5BB54),(0x1D06CB4,0x1D06CD2))
NATIVE_SCRIPT = bytes.fromhex('83580010050245011e000000003a836a008359001004021240008300003f')


def party_code():
    # r0 battler -> r0 original Pokemon*, r1 BattlePokemon*, or r0=0.
    # Keep the original party identity even while Transform changes the battler.
    # The original Mega flags use player byte1 bits2..7 and enemy byte2 bits0..5.
    return _assemble([
        ('h',0xB5F0,0x0004,0x2804),('b',2,'no'),
        ('ldr',1,0x0202406C),('h',0x7809,0x428C),('b',2,'no'),
        ('h',0x2558,0x4365),('ldr',0,MONS),('h',0x182D),
        ('h',0x0060),('ldr',1,INDEXES),('h',0x5A0E,0x2E06),('b',2,'no'),
        ('h',0x0020),*_call(GET_SIDE),('h',0x0007),
        ('ldr',1,MEGA),('h',0x6809,0x2900),('b',0,'no'),
        ('h',0x2800),('b',1,'enemy'),
        ('h',0x7849,0x0889),('ldr',7,PLAYER),('b',14,'flag'),
        ('label','enemy'),('h',0x7889),('ldr',7,ENEMY),
        ('label','flag'),('h',0x2001,0x40B0,0x4201),('b',0,'no'),
        ('h',0x2064,0x4370,0x183F,0x0038,0x210B,0x2200),*_call(GET_DATA),
        ('h',0x28A0),('b',1,'no'),('h',0x0038,0x0029,0xBDF0),
        ('label','no'),('h',0x2000,0xBDF0),('label','call'),('h',0x4718),
    ])


def find_code(profiles):
    return _assemble([
        ('ldr',2,profiles),('label','next'),('h',0x8813,0x2B00),('b',0,'none'),
        ('h',0x4298),('b',0,'found'),('h',0x3210),('b',14,'next'),
        ('label','found'),('h',0x0010,0x4770),
        ('label','none'),('h',0x2000,0x4770),
    ])


def find_banks_code(profiles,extra,next_profiles=None,more_profiles=None):
    instructions=[
        ('ldr',2,profiles),('label','next'),('h',0x8813,0x2B00),('b',0,'extra'),
        ('h',0x4298),('b',0,'found'),('h',0x3210),('b',14,'next'),
        ('label','extra'),('ldr',2,extra),('label','next_extra'),
        ('h',0x8813,0x2B00),('b',0,'none' if next_profiles is None else 'third'),
        ('h',0x4298),('b',0,'found'),('h',0x3210),('b',14,'next_extra'),
    ]
    if next_profiles is not None:
        instructions += [
            ('label','third'),('ldr',2,next_profiles),('label','next_third'),
            ('h',0x8813,0x2B00),('b',0,'none' if more_profiles is None else 'fourth'),
            ('h',0x4298),('b',0,'found'),('h',0x3210),('b',14,'next_third'),
        ]
    if more_profiles is not None:
        instructions += [
            ('label','fourth'),('ldr',2,more_profiles),('label','next_fourth'),
            ('h',0x8813,0x2B00),('b',0,'none'),
            ('h',0x4298),('b',0,'found'),('h',0x3210),('b',14,'next_fourth'),
        ]
    return _assemble(instructions+[
        ('label','found'),('h',0x0010,0x4770),
        ('label','none'),('h',0x2000,0x4770),
    ])


def party_code_v2(find,dual=False):
    # r0 Pokemon*, r1 BattlePokemon*, r2 matching profile. The party Mega
    # flags distinguish the physical member independently of Transform.
    choose_stone=[]
    if dual:
        choose_stone=[('h',0x281A),('b',1,'profile'),
            ('h',0x0006,0x0038,0x210C,0x2200),*_call(GET_DATA),('h',0x0001,0x0030),
            ('label','profile')]
    return _assemble([
        ('h',0xB5F0,0x0004,0x2804),('b',2,'no'),
        ('ldr',1,0x0202406C),('h',0x7809,0x428C),('b',2,'no'),
        ('h',0x2558,0x4365),('ldr',0,MONS),('h',0x182D),
        ('h',0x0060),('ldr',1,INDEXES),('h',0x5A0E,0x2E06),('b',2,'no'),
        ('h',0x0020),*_call(GET_SIDE),('h',0x0007),
        ('ldr',1,MEGA),('h',0x6809,0x2900),('b',0,'no'),
        ('h',0x2800),('b',1,'enemy'),
        ('h',0x7849,0x0889),('ldr',7,PLAYER),('b',14,'flag'),
        ('label','enemy'),('h',0x7889),('ldr',7,ENEMY),
        ('label','flag'),('h',0x2001,0x40B0,0x4201),('b',0,'no'),
        ('h',0x2064,0x4370,0x183F,0x0038,0x210B,0x2200),*_call(GET_DATA),
        *choose_stone,*_call(find),('h',0x2800),('b',0,'no'),('h',0x0002,0x0038,0x0029,0xBDF0),
        ('label','no'),('h',0x2000,0xBDF0),('label','call'),('h',0x4718),
    ])


def member_code_v2(party):
    return _assemble([
        ('h',0xB510),*_call(party),('h',0x2800),('b',0,'done'),
        ('h',0x0004,0x8810,0x880B,0x4283),('b',1,'no'),
        ('h',0x0008,0x3050,0x6803),('ldr',0,TRANSFORMED),('h',0x4218),('b',1,'no'),
        ('h',0x0020),('b',14,'done'),('label','no'),('h',0x2000),
        ('label','done'),('h',0xBD10),('label','call'),('h',0x4718),
    ])


def stats_code_v2(member,projected):
    return _assemble([
        ('h',0xB530,0xB099),*_call(member),('h',0x2800),('b',0,'done'),
        ('h',0x0014,0x000D,0x0001,0x4668,0x2264),*_call(MEMCPY),
        ('h',0x4668,0x0021,0x3108,0x8822),*_call(projected),
        ('h',0xA916,0x8848,0x8068,0x8888,0x80A8,0x88C8,0x80E8,
          0x8908,0x8128,0x8948,0x8168,0x0028,0x0021),
        ('label','done'),('h',0xB019,0xBD30),('label','call'),('h',0x4718),
    ])


def apply_code_v2(stats):
    return _assemble([
        ('h',0xB510,0x0004),*_call(stats),('h',0x2800),('b',0,'done'),
        ('h',0x3021,0x7B8A,0x7002,0x7BCA,0x7042,0x888A,0x0064),
        ('ldr',0,ABILITIES),('h',0x5302),
        ('label','done'),('h',0xBD10),('label','call'),('h',0x4718),
    ])


def weight_code_v2(member):
    return _assemble([
        ('h',0xB40F,0x0028),*_call(member),('h',0x2800),('b',0,'ordinary'),
        ('h',0x88D4,0xBC0F),('b',14,'modifiers'),
        ('label','ordinary'),('h',0xBC0F,0x0004),
        ('label','modifiers'),('h',0x2101,0x0028),*_call(0x09D45ABD),
        *_jump(0x09D5E335),('label','call'),('h',0x4718),
    ])


def member_code(party):
    return _assemble([
        ('h',0xB500),*_call(party),('h',0x2800),('b',0,'done'),
        ('h',0x880A,0x2AA0),('b',1,'no'),('h',0x000A,0x3250,0x6812),
        ('ldr',3,TRANSFORMED),('h',0x421A),('b',0,'done'),
        ('label','no'),('h',0x2000),('label','done'),('h',0xBD00),
        ('label','call'),('h',0x4718),
    ])


def target_code(party):
    # An already transformed form has no further FB target in the original
    # engine. Apply that rule to this same-ID active member. This also prevents
    # the original turn/AI preview from importing its ordinary party stats.
    return _assemble([
        ('h',0xB507,0x29FB),('b',1,'ordinary'),('h',0x2804),('b',2,'ordinary'),
        *_call(party),('h',0x2800),('b',0,'ordinary'),
        ('h',0xBC0F,0x2000,0x4718),
        ('label','ordinary'),('h',0xBC0F,0x469E,0xB5F0,0x0004,0x2003,0xB087),
        *_jump(0x09D6AC99),('label','call'),('h',0x4718),
    ])


def stats_code(member,projected,profile):
    # All stock calculator writes land in a 100-byte stack copy of the party mon.
    return _assemble([
        ('h',0xB530,0xB099),*_call(member),('h',0x2800),('b',0,'done'),
        ('h',0x000D,0x0001,0x4668,0x2264),*_call(MEMCPY),
        ('h',0x4668),('ldr',1,profile),('h',0x22A0),*_call(projected),
        ('h',0xA916,0x8848,0x8068,0x8888,0x80A8,0x88C8,0x80E8,
          0x8908,0x8128,0x8948,0x8168,0x0028),
        ('label','done'),('h',0xB019,0xBD30),('label','call'),('h',0x4718),
    ])


def apply_code(stats):
    return _assemble([
        ('h',0xB510,0x0004),*_call(stats),('h',0x2800),('b',0,'done'),
        ('h',0x3021,0x210B,0x7001,0x2110,0x7041,0x0064),
        ('ldr',0,ABILITIES),('ldr',1,ABILITY),('h',0x5301),
        ('label','done'),('h',0xBD10),('label','call'),('h',0x4718),
    ])


def commit_code(apply):
    return _assemble([
        ('h',0xB40F,0x0020),*_call(apply),('h',0xBC0F,0x2358,0x2103,0x4363,0x52FE),
        ('ldr',3,0x020244A8),*_jump(0x09D5BB01),
        ('label','call'),('h',0x4718),
    ])


def arrive_code(apply):
    return _assemble([
        ('h',0xB40F,0x7830),*_call(apply),('h',0xBC0F,0x0E02),
        ('ldr',0,0x020243D0),('h',0x3029,0x1810),*_jump(0x0804C9B9),
        ('label','call'),('h',0x4718),
    ])


def level_code(member,stats):
    # r4 is the exact party record receiving EXP. Other members keep their raw
    # split/swap stats, types and effective abilities when that record levels up.
    return _assemble([
        ('h',0xB40F),('ldr',0,ACTIVE),('h',0x7800),*_call(member),
        ('h',0x4284),('b',1,'done'),('ldr',0,ACTIVE),('h',0x7800),*_call(stats),
        ('label','done'),('h',0xBC0F),('ldr',2,0x02024474),
        ('h',0x7F13,0x3301,0x7713),*_jump(0x09D5B00F),
        ('label','call'),('h',0x4718),
    ])


def weight_code(member):
    # Replace the species base weight before the existing effective ability,
    # Float Stone and Autotomize calculations. Preserve their native ordering.
    return _assemble([
        ('h',0xB40F,0x0028),*_call(member),('h',0x2800),('b',0,'ordinary'),
        ('h',0xBC0F),('ldr',4,WEIGHT),('b',14,'modifiers'),
        ('label','ordinary'),('h',0xBC0F,0x0004),
        ('label','modifiers'),('h',0x2101,0x0028),*_call(0x09D45ABD),
        *_jump(0x09D5E335),('label','call'),('h',0x4718),
    ])


def protean_code():
    # Enter only after the native effective-ability, Struggle, reflection and
    # same-type checks. Retain all other packed battle-tail state.
    return _assemble([
        ('h',0xB40F,0x7820,0x2101,0x4081,0x683A),('ldr',3,PROTEAN_STATE),
        ('h',0x18D2,0x7813,0x420B),('b',1,'used'),
        ('h',0x430B,0x7013,0xBC0F,0x7820,0x9A03,0x0043,0x5AD1),
        *_jump(0x09D54F25),('label','used'),('h',0xBC0F),*_jump(0x09D54F53),
    ])


def protean_switch_code():
    # The actual incoming battler has already received its native 88B copy.
    return _assemble([
        ('h',0xB40F,0x7830,0x2101,0x4081),('ldr',2,0x02024218),
        ('h',0x6812),('ldr',3,PROTEAN_STATE),('h',0x18D2,0x7813,0x438B,0x7013,0xBC0F,
          0x7830,0x1C01,0x4379,0x1909),('ldr',2,0x0804C97D),('h',0x4710),
    ])


def pyroar_alias_code():
    # The FB path has already read the held effect, species and evolution.
    # Retain the FB effect-comparison flags and the FD landing at 1D6AD76. The
    # FD BEQ now enters the same aligned trampoline after its original gates.
    # Only the exact
    # female self-FB row may share the male stone's native target field.
    return _assemble([
        ('h',0xB406),('b',1,'no'),('h',0x8898,0x4286),('b',0,'yes'),
        ('ldr',2,721),('h',0x4296),('b',1,'no'),
        ('ldr',2,999),('h',0x4290),('b',1,'no'),('h',0x2C8B),('b',1,'no'),
        ('h',0x9A04),('ldr',1,999),('h',0x428A),('b',1,'no'),
        ('h',0x9A03),('ldr',1,780),('h',0x428A),('b',1,'no'),
        ('h',0x9A05,0x2AFB),('b',1,'no'),('h',0x881A,0x2AFB),('b',1,'no'),
        ('h',0x885A),('ldr',1,780),('h',0x428A),('b',1,'no'),
        ('label','yes'),('h',0xBC06),*_jump(0x09D6ADAA),
        ('label','no'),('h',0xBC06),*_jump(0x09D6ADAE),
    ])


def pyroar_hook(address):
    return bytes.fromhex('00480047')+struct.pack('<I',address+1)


def find_latest_code(legacy,latest):
    # Existing unambiguous species keep their scalar lookup. Raichu selects
    # between its two profiles using the original party member's held stone.
    return _assemble([
        ('h',0xB510,0x0004,0x281A),('b',0,'latest'),*_call(legacy),
        ('h',0x2800),('b',1,'done'),
        ('label','latest'),('h',0x0020),('ldr',2,latest),
        ('label','next'),('h',0x8813,0x2B00),('b',0,'none'),
        ('h',0x4298),('b',1,'advance'),('h',0x281A),('b',1,'found'),
        ('h',0x8853,0x4299),('b',0,'found'),
        ('label','advance'),('h',0x3210),('b',14,'next'),
        ('label','found'),('h',0x0010),('b',14,'done'),
        ('label','none'),('h',0x2000),('label','done'),('h',0xBD10),
        ('label','call'),('h',0x4718),
    ])


def family_alias_code(table):
    # Stack offsets include this wrapper's saved r1/r2/r4. All native FB/FD
    # eligibility and ordinary equal-target paths remain shared.
    return _assemble([
        ('h',0xB416),('b',1,'no'),('h',0x8898,0x4286),('b',0,'yes'),
        ('h',0x2C8B),('b',1,'no'),('h',0x9A06,0x2AFB),('b',1,'no'),
        ('h',0x881A,0x2AFB),('b',1,'no'),('h',0x9A05,0x4282),('b',1,'no'),
        ('h',0x9C04,0x885A,0x42A2),('b',1,'no'),('ldr',1,table),
        ('label','next'),('h',0x880A,0x2A00),('b',0,'no'),
        ('h',0x4296),('b',1,'advance'),('h',0x884A,0x4290),('b',1,'advance'),
        ('h',0x888A,0x4294),('b',0,'yes'),
        ('label','advance'),('h',0x3106),('b',14,'next'),
        ('label','yes'),('h',0xBC16),*_jump(0x09D6ADAA),
        ('label','no'),('h',0xBC16),*_jump(0x09D6ADAE),
    ])


def programs(at, *, compact=False):
    def stone(profile):
        ident = profile['stone']
        return MOVED.get(ident, ident) if compact else ident

    result = {
        'party':party_code(),'member':member_code(at['party']),
        'stats':stats_code(at['member'],at['projected'],at['profile']),
        'apply':apply_code(at['stats']),'projected':mega.projected_code(),'profile':MEGA_STATS,
        'target':target_code(at['party']),'commit':commit_code(at['apply']),'arrive':arrive_code(at['apply']),
        'level':level_code(at['member'],at['stats']),'weight':weight_code(at['member']),
    }
    if 'find' in at:
        result.update({
            'party':party_code_v2(at['find']),'member':member_code_v2(at['party']),
            'stats':stats_code_v2(at['member'],at['projected']),'apply':apply_code_v2(at['stats']),
            'weight':weight_code_v2(at['member']),'find':find_code(at['profile']),
            'profile':PROFILE.pack(SPECIES,STONE,ABILITY,WEIGHT,MEGA_STATS)
                +PROFILE.pack(MEGANIUM,MEGANIUM_STONE,MEGANIUM_ABILITY,MEGANIUM_WEIGHT,MEGANIUM_STATS)+b'\0\0',
            'meganium_text':encode_text(MEGANIUM_TEXT),
        })
        if 'excadrill_text' in at:
            profiles=BATCH_PROFILES
            extra=()
            magic,parts,directory=MAGIC_V3,PARTS_V3,DIRECTORY_V3
            if 'chandelure_text' in at:
                extra=EXTRA_PROFILES
                magic,parts,directory=MAGIC_V4,PARTS_V4,DIRECTORY_V4
                result['profile_extra']=b''.join(PROFILE.pack(profile['species'],stone(profile),
                    profile['ability'],profile['weight'],profile['stats']) for profile in extra)+b'\0\0'
                result['find']=find_banks_code(at['profile'],at['profile_extra'])
            result['profile']=result['profile'][:-2]+b''.join(
                PROFILE.pack(profile['species'],stone(profile),profile['ability'],
                             profile['weight'],profile['stats']) for profile in profiles)+b'\0\0'
            for profile in (*profiles,*extra):
                result[profile['key']]=encode_text('让'+profile['name']+'在战斗中超级进化，沿用原有外观。')
            if 'baxcalibur_text' in at:
                newest=NEXT_PROFILES+CHAMPIONS_PROFILES if 'protean' in at else NEXT_PROFILES
                if 'skarmory_text' in at:newest+=REGULATION_PROFILES
                result['profile_next']=b''.join(PROFILE.pack(profile['species'],stone(profile),
                    profile['ability'],profile['weight'],profile['stats']) for profile in newest)+b'\0\0'
                result['find']=find_banks_code(at['profile'],at['profile_extra'],at['profile_next'])
                for profile in newest:
                    result[profile['key']]=encode_text('让'+profile['name']+'在战斗中超级进化，沿用原有外观。')
                if 'protean' in at:
                    result['protean']=protean_code()
                    result['protean_switch']=protean_switch_code()
                    result['protean_text']=encode_text(PROTEAN_TEXT)
                    if 'pyroar_alias' in at:
                        result['profile_more']=b''.join(PROFILE.pack(species,stone(profile),
                            profile['ability'],profile['weight'],profile['stats'])
                            for profile in ROSTER_PROFILES
                            for species in (profile['species'],*profile.get('aliases',())))+b'\0\0'
                        result['find']=find_banks_code(at['profile'],at['profile_extra'],
                                                      at['profile_next'],at['profile_more'])
                        result['pyroar_alias']=pyroar_alias_code()
                        for profile in ROSTER_PROFILES:
                            result[profile['key']]=encode_text('让'+profile['name']+'在战斗中超级进化，沿用原有外观。')
                        if 'scovillain_text' in at:
                            result['party']=party_code_v2(at['find'],dual=True)
                            result['find_legacy']=result['find']
                            result['find']=find_latest_code(at['find_legacy'],at['profile_latest'])
                            result['profile_latest']=b''.join(PROFILE.pack(species,stone(profile),
                                profile['ability'],profile['weight'],profile['stats'])
                                for profile in LATEST_PROFILES
                                for species in (profile['species'],*profile.get('aliases',())))+b'\0\0'
                            result['alias_families']=b''.join(struct.pack('<3H',profile['species'],alias,stone(profile))
                                for profile in (*ROSTER_PROFILES,*LATEST_PROFILES)
                                for alias in profile.get('aliases',()))+b'\0\0'
                            result['pyroar_alias']=family_alias_code(at['alias_families'])
                            for profile in LATEST_PROFILES:
                                form='为'+profile['form_label']+'形态' if 'form_label' in profile else ''
                                result[profile['key']]=encode_text('让'+profile['name']+'在战斗中超级进化'+form+'，沿用原有外观。')
                            result['directory']=DIRECTORY_V9.pack(*(at[key] for key in PARTS_V9))
                            result['commit'] += MAGIC_V9 + struct.pack('<I',at['directory'])
                        else:
                            result['directory']=DIRECTORY_V8.pack(*(at[key] for key in PARTS_V8))
                            result['commit'] += MAGIC_V8 + struct.pack('<I',at['directory'])
                    elif 'skarmory_text' in at:
                        result['directory']=DIRECTORY_V7.pack(*(at[key] for key in PARTS_V7))
                        result['commit'] += MAGIC_V7 + struct.pack('<I',at['directory'])
                    else:
                        result['directory']=DIRECTORY_V6.pack(*(at[key] for key in PARTS_V6))
                        result['commit'] += MAGIC_V6 + struct.pack('<I',at['directory'])
                else:
                    result['directory']=DIRECTORY_V5.pack(*(at[key] for key in PARTS_V5))
                    result['commit'] += MAGIC_V5 + struct.pack('<I',at['directory'])
            else:
                result['commit'] += magic + directory.pack(*(at[key] for key in parts))
        else:
            result['commit'] += MAGIC_V2 + DIRECTORY_V2.pack(*(at[key] for key in PARTS_V2))
    else:
        result['commit'] += MAGIC + DIRECTORY.pack(*(at[key] for key in PARTS))
    return result


def hook(key,address):
    site=HOOKS[key] if key in HOOKS else PROTEAN_HOOKS[key]
    return bytes.fromhex('014b1847c046' if site&2 else '004b1847')+struct.pack('<I',address+1)


def protean_switch_fixed_hook(address):
    """Preserve the original live r3 species-table pointer on switch-in."""
    old=hook('protean_switch',address)
    if old[:4]!=bytes.fromhex('004b1847'):
        raise RomError('Protean switch hook format differs')
    # The original displaced first instruction reloads r0 from r6.  The
    # trampoline saves/restores r3 and the remaining native code still uses it.
    return bytes.fromhex('00480047')+old[4:]


FALINKS_ABILITY_OFFSET = 4 + PROFILE.size * next(
    index for index, profile in enumerate(ROSTER_PROFILES) if profile['species'] == 1171
)
FALINKS_DEFIANT = struct.pack('<H', 128)


class _NativeView:
    """Present exact original hook bytes to the already complete native owners."""
    def __init__(self,rom):
        self.rom = rom

    def __getattr__(self,name):
        return getattr(self.rom,name)

    def read(self,start,size):
        data = bytearray(self.rom.read(start,size))
        for key,site in HOOKS.items():
            left,right = max(start,site),min(start+size,site+len(BEFORE[key]))
            if left<right:
                data[left-start:right-start] = BEFORE[key][left-site:right-site]
        if self.rom.read(REVERT_SITE,len(REVERT_AFTER))==REVERT_AFTER:
            left,right=max(start,REVERT_SITE),min(start+size,REVERT_SITE+len(REVERT_BEFORE))
            if left<right:data[left-start:right-start]=REVERT_BEFORE[left-REVERT_SITE:right-REVERT_SITE]
        for key,site in PROTEAN_HOOKS.items():
            left,right=max(start,site),min(start+size,site+len(PROTEAN_BEFORE[key]))
            if left<right:data[left-start:right-start]=PROTEAN_BEFORE[key][left-site:right-site]
        left,right=max(start,PYROAR_SITE),min(start+size,PYROAR_SITE+len(PYROAR_BEFORE))
        if left<right:data[left-start:right-start]=PYROAR_BEFORE[left-PYROAR_SITE:right-PYROAR_SITE]
        left,right=max(start,PYROAR_FD_SITE),min(start+size,PYROAR_FD_SITE+len(PYROAR_FD_BEFORE))
        if left<right:data[left-start:right-start]=PYROAR_FD_BEFORE[left-PYROAR_FD_SITE:right-PYROAR_FD_SITE]
        if (start < native_weight_modifiers.EXIT + len(native_weight_modifiers.EXIT_BEFORE)
                and start + size > native_weight_modifiers.ENTRY):
            for site, before in native_weight_modifiers.native_dependencies(self.rom).items():
                left, right = max(start, site), min(start + size, site + len(before))
                if left < right:
                    data[left-start:right-start] = before[left-site:right-site]
        return bytes(data)


def _closure(data,base,count,installed):
    for species in range(count):
        for slot in range(5):
            row = struct.unpack_from('<4H',data,base+40*species+8*slot)
            if installed and species==SPECIES and slot==0:
                if struct.pack('<4H',*row)!=EVOLUTION:
                    raise RomError('Mega Feraligatr self evolution row differs')
                continue
            if 0xFA<=row[0]<=0xFD and (row[1]==STONE or row[2] in (SPECIES,1099)):
                raise RomError(f'Mega Feraligatr stone already participates in evolution {species}/{slot}')


def _source(rom):
    if rom.sha256!=VERIFIED_SHA256:
        raise RomError('Mega Feraligatr source fingerprint differs')
    root = Path(__file__).resolve().parents[2]/'references/ue56-upstream'
    if any(hashlib.sha256((root/path).read_bytes()).hexdigest()!=digest for path,digest in RULES.items()):
        raise RomError('Mega Feraligatr pinned form data differs')
    if any(rom.source[site:site+len(BEFORE[key])]!=BEFORE[key] for key,site in HOOKS.items()):
        raise RomError('Mega Feraligatr native source hooks differ')
    if rom.source[REVERT_SITE:REVERT_SITE+len(REVERT_BEFORE)]!=REVERT_BEFORE:
        raise RomError('Mega native reversion source differs')
    if any(rom.source[site:site+len(PROTEAN_BEFORE[key])]!=PROTEAN_BEFORE[key]
           for key,site in PROTEAN_HOOKS.items()):
        raise RomError('Mega Protean native source hooks differ')
    if rom.source[PYROAR_SITE:PYROAR_SITE+len(PYROAR_BEFORE)]!=PYROAR_BEFORE:
        raise RomError('Mega Pyroar native item and evolution comparison differs')
    if rom.source[PYROAR_FD_SITE:PYROAR_FD_SITE+len(PYROAR_FD_BEFORE)]!=PYROAR_FD_BEFORE:
        raise RomError('Mega Pyroar native FD landing differs')
    if rom.source[0x1D06CB4:0x1D06CD2]!=NATIVE_SCRIPT:
        raise RomError('Mega Feraligatr native Mega presentation script differs')
    _closure(rom.source,TABLES['evolutions'][0],SOURCE_COUNT,False)


def _rows(rom,installed, *, minimum_species=1320):
    table,_ = item_layout(rom)
    evo = rom.pointer(0x1D0020C)
    owner = next((end for start,end in rom.allocations if start==evo),None)
    if owner is None or (owner-evo)%40 or (owner-evo)//40<minimum_species:
        raise RomError('Mega Feraligatr requires the complete current evolution allocation')
    expected = EVOLUTION+bytes(32) if installed else bytes(40)
    if rom.read(evo+40*SPECIES,40)!=expected:
        raise RomError('Mega Feraligatr original five evolution slots differ')
    original = rom.source[ITEM_TABLE+STONE*ITEM_STRIDE:ITEM_TABLE+(STONE+1)*ITEM_STRIDE]
    row = bytearray(rom.read(table+STONE*ITEM_STRIDE,ITEM_STRIDE))
    if (decode_text(original[:14])!='大力鳄石' or original[18]!=139
            or struct.unpack_from('<I',original,40)[0]!=1099
            or struct.unpack_from('<I',row,40)[0]!=(SPECIES if installed else 1099)):
        raise RomError('Mega Feraligatr exact legacy stone differs')
    struct.pack_into('<I',row,40,1099)
    if bytes(row)!=original or rom.read(rom.pointer(0x1BC)+28*SPECIES,8)!=BASE_STATS:
        raise RomError('Mega Feraligatr normal species or legacy item prefix differs')
    _closure(rom.data,evo,(owner-evo)//40,installed)
    return table,evo


def _meganium_rows(rom,installed,addresses=None):
    table,_ = item_layout(rom)
    evo = rom.pointer(0x1D0020C)
    original = rom.source[ITEM_TABLE+MEGANIUM_STONE*ITEM_STRIDE:ITEM_TABLE+(MEGANIUM_STONE+1)*ITEM_STRIDE]
    row = rom.read(table+MEGANIUM_STONE*ITEM_STRIDE,ITEM_STRIDE)
    if (decode_text(original[:14])!='New Item' or original[18:20]!=b'\0\0'
            or original[40:44]!=bytes(4)):
        raise RomError('Mega Meganium requires the exact unused source stone slot')
    if not installed:
        if row!=original or rom.read(evo+40*MEGANIUM,40)!=bytes(40):
            raise RomError('Mega Meganium reserved stone or original evolution slots differ')
    else:
        expected=bytearray(original)
        expected[:14]=encode_text('大竺葵石',14)
        expected[18]=139
        struct.pack_into('<I',expected,20,addresses['meganium_text'])
        struct.pack_into('<I',expected,40,MEGANIUM)
        if row!=bytes(expected) or rom.read(evo+40*MEGANIUM,40)!=MEGANIUM_EVOLUTION+bytes(32):
            raise RomError('Mega Meganium complete stone or self evolution row differs')
    if rom.read(rom.pointer(0x1BC)+28*MEGANIUM,8)!=MEGANIUM_BASE:
        raise RomError('Mega Meganium original ordinary stats differ')
    stats=rom.pointer(0x1BC)
    stats_end=next((end for start,end in rom.allocations if start==stats),None)
    if stats_end is None or (stats_end-stats)%28:
        raise RomError('Mega Meganium requires the complete ordinary species table')
    for data,base,count in ((rom.source,TABLES['species'][0],SOURCE_COUNT),
                            (rom.data,stats,(stats_end-stats)//28)):
        for species in range(count):
            if MEGANIUM_STONE in struct.unpack_from('<2H',data,base+28*species+12):
                raise RomError(f'Mega Meganium reserved stone is a wild held item for {species}')
    end=next(end for start,end in rom.allocations if start==evo)
    for species in range((end-evo)//40):
        for slot in range(5):
            method,item,target,_=struct.unpack('<4H',rom.read(evo+40*species+8*slot,8))
            if installed and species==MEGANIUM and slot==0:continue
            if (method and item==MEGANIUM_STONE) or (0xFA<=method<=0xFD and target==MEGANIUM):
                raise RomError(f'Mega Meganium stone already participates in evolution {species}/{slot}')
    return table,evo


def _batch_dependencies(rom):
    from . import native_champions_protect, native_reuse_abilities
    native_champions_protect._owner(rom)
    names,descriptions=rom.pointer(0x1C0),rom.pointer(0x1C4)
    for ability,name in ((104,'破格'),(381,'贯穿钻'),(385,'鳗鳗高升')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Mega batch existing ability identity differs')
    project=SimpleNamespace(rom=rom,
        ability_addition=SimpleNamespace(record_width='added_ids_u16',
            layout={'names':names,'descriptions':descriptions}),
        move_addition=SimpleNamespace(offset=lambda key:rom.pointer(0x1CC)))
    issues=native_reuse_abilities.validate(project)
    if issues:
        raise RomError(issues[0]['message'])


def _added_ordinary(rom,profile,stats,stats_end):
    from . import dex_alias_guard, gen9, native_dex_entries, native_dex_packed
    species,index=profile['species'],profile['entry_index']
    entry=gen9.load_pack()['species'][index]
    canonical=json.dumps(entry,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode('utf8')
    if (hashlib.sha256(canonical).hexdigest()!=profile['entry_sha256']
            or entry['key']!=profile['entry_key'] or entry['national_dex']!=profile['national_dex']
            or SOURCE_COUNT+index!=species or (stats_end-stats)%28
            or species>=(stats_end-stats)//28):
        raise RomError('Mega added ordinary species pack identity or complete table differs')
    names,abilities=rom.pointer(0x144),rom.pointer(0x1D73A50)
    count=(stats_end-stats)//28
    for base,stride in ((names,11),(abilities,6)):
        if not any(start==base and base+count*stride<=end for start,end in rom.allocations):
            raise RomError('Mega added ordinary name or ability table lacks complete ownership')
    if (rom.read(stats+species*28,28)!=profile['ordinary_record']
            or rom.read(names+species*11,11)!=encode_text(profile['name'],11)
            or rom.read(abilities+species*6,6)!=profile['ordinary_abilities']):
        raise RomError('Mega added ordinary species complete name, fields or abilities differ')
    project=SimpleNamespace(rom=rom)
    if (not native_dex_packed.recognize(rom) or not native_dex_entries.recognize(rom)
            or native_dex_packed.validate(project) or native_dex_entries.validate(project)
            or rom.read(dex_alias_guard._mapping(rom)+2*(species-1),2)!=struct.pack('<H',profile['national_dex'])):
        raise RomError('Mega added ordinary species native Pokédex identity differs')


def _batch_rows(rom,installed,addresses=None,profiles=BATCH_PROFILES):
    table,item_count=item_layout(rom)
    stats,evo=rom.pointer(0x1BC),rom.pointer(0x1D0020C)
    stats_end=next(end for start,end in rom.allocations if start==stats)
    evo_end=next(end for start,end in rom.allocations if start==evo)
    for profile in profiles:
        species,stone=profile['species'],current_id(rom, profile['stone'])
        family=(species,*profile.get('aliases',()))
        evolutions=tuple(current_id(rom, row['stone']) for row in profiles if row['species']==species)
        if 'entry_index' in profile:
            _added_ordinary(rom,profile,stats,stats_end)
        else:
            if not 0<=species<SOURCE_COUNT:
                raise RomError('Mega ordinary species has no verified source or added identity')
            source_name=TABLES['species_names'][0]+11*species
            if (decode_text(rom.source[source_name:source_name+11])!=profile['name']
                    or rom.read(stats+28*species,8)!=profile['base']):
                raise RomError('Mega batch ordinary species identity or stats differ')
        for alias in profile.get('aliases',()):
            source_name=TABLES['species_names'][0]+11*alias
            source_stats=TABLES['species'][0]+28*alias
            if (not 0<=alias<SOURCE_COUNT or alias>=(stats_end-stats)//28
                    or decode_text(rom.source[source_name:source_name+11])!=profile['name']
                    or rom.source[source_stats:source_stats+8]!=profile['base']
                    or rom.read(stats+28*alias,8)!=profile['base']):
                raise RomError('Mega batch exact ordinary alias identity or stats differ')
            alias_evolution=(b''.join(struct.pack('<4H',0xFB,item,alias,0) for item in evolutions)
                             +bytes(40-8*len(evolutions))) if installed else bytes(40)
            if rom.read(evo+40*alias,40)!=alias_evolution:
                raise RomError('Mega batch complete ordinary alias evolution differs')
        if 'stone_name' in profile:
            if (stone>=800+item_count or not any(start==table and table+(800+item_count)*ITEM_STRIDE<=end
                                           for start,end in rom.allocations)):
                raise RomError('Mega batch named stone requires the complete existing item table')
            original=bytearray(rom.source[ITEM_TABLE+181*ITEM_STRIDE:ITEM_TABLE+182*ITEM_STRIDE])
            original[:14]=encode_text(profile['stone_name'],14)
            struct.pack_into('<H',original,14,stone)
            original[16:20]=bytes(4)
            struct.pack_into('<I',original,20,GBA_BASE+0xBE1CD4)
            placeholder=encode_text('效果待实现')
            if ((0xBE1CD4,0xBE1CD4+len(placeholder)) not in rom.allocations
                    or rom.read(0xBE1CD4,len(placeholder))!=placeholder):
                raise RomError('Mega batch named stone original placeholder text differs')
        else:
            original=rom.source[ITEM_TABLE+stone*ITEM_STRIDE:ITEM_TABLE+(stone+1)*ITEM_STRIDE]
            if (decode_text(original[:14])!='New Item' or original[18:20]!=bytes(2)
                    or original[40:44]!=bytes(4)):
                raise RomError('Mega batch requires an exact unused source stone slot')
        expected=bytearray(original)
        evolution=bytes(40)
        if installed:
            if 'stone_name' not in profile:expected[:14]=encode_text(profile['name']+'石',14)
            expected[18]=139
            struct.pack_into('<I',expected,20,addresses[profile['key']])
            struct.pack_into('<I',expected,40,species)
            evolution=b''.join(struct.pack('<4H',0xFB,item,species,0) for item in evolutions)
            evolution+=bytes(40-len(evolution))
        if (rom.read(table+stone*ITEM_STRIDE,ITEM_STRIDE)!=bytes(expected)
                or rom.read(evo+40*species,40)!=evolution):
            raise RomError('Mega batch complete stone or evolution row differs')
        for data,base,count in ((rom.source,TABLES['species'][0],SOURCE_COUNT),
                                (rom.data,stats,(stats_end-stats)//28)):
            for other in range(count):
                if stone in struct.unpack_from('<2H',data,base+28*other+12):
                    raise RomError(f'Mega batch stone is a wild held item for {other}')
        for other in range((evo_end-evo)//40):
            for slot in range(5):
                method,item,target,_=struct.unpack('<4H',rom.read(evo+40*other+8*slot,8))
                if installed and other in family and slot<len(evolutions):continue
                if (method and item==stone) or (0xFA<=method<=0xFD and target in family):
                    raise RomError(f'Mega batch stone already participates in evolution {other}/{slot}')
    return table,evo


def _extra_dependencies(rom):
    names=rom.pointer(0x1C0)
    for ability,name in ((151,'穿透'),(260,'硬壳盔甲'),(26,'飘浮'),
                         (171,'防弹'),(136,'多重鳞片'),(181,'硬爪')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Mega second batch native ability identity differs')


def _next_dependencies(rom):
    from . import thermal_exchange
    names,descriptions=rom.pointer(0x1C0),rom.pointer(0x1C4)
    for ability,name in ((345,'热交换'),(187,'妖精气场'),(126,'唱反调')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Mega Champions batch existing ability identity differs')
    project=SimpleNamespace(rom=rom,ability_addition=SimpleNamespace(record_width='added_ids_u16',
        layout={'names':names,'descriptions':descriptions}))
    if (tuple(rom.read(site,4) for site in thermal_exchange.HOOKS)==thermal_exchange.BEFORE
            or thermal_exchange.validate(project)):
        raise RomError('Mega Champions batch requires the complete Thermal Exchange owner')


def _protean_dependencies(rom):
    from . import native_cud_chew, native_terastal_type_lock
    if native_cud_chew.storage_size(rom)<0x15C:
        raise RomError('Protean requires the reviewed expanded battle allocation')
    names=rom.pointer(0x1C0)
    for ability,name in ((80,'变幻自如'),(336,'自由者')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Protean or Libero native ability identity differs')
    view=_NativeView(rom)
    for start,end in PROTEAN_WINDOWS:
        actual = native_terastal_type_lock.original_bytes(
            rom, start, view.read(start,end-start), (native_terastal_type_lock.PROTEAN,))
        if actual!=rom.source[start:end]:
            raise RomError('Protean native eligibility, type update or incoming switch differs')


def _regulation_dependencies(rom):
    from . import champions_stalwart
    champions_stalwart.owner(rom)
    names=rom.pointer(0x1C0)
    for ability,name in ((340,'坚毅'),(37,'大力士'),(181,'硬爪'),(229,'无形拳')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Mega regulation batch native ability identity differs')


def _roster_dependencies(rom):
    from . import rocky_payload
    names,descriptions=rom.pointer(0x1C0),rom.pointer(0x1C4)
    for ability,name in ((26,'飘浮'),(99,'无防守'),(89,'铁拳'),(201,'怒火冲天'),
                         (4,'战斗盔甲'),(144,'再生力'),(91,'适应力'),(386,'火焰鬃毛')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Mega roster batch native ability identity differs')
    project=SimpleNamespace(rom=rom,adapter=SimpleNamespace(ability_count=388),
        ability_addition=SimpleNamespace(record_width='added_ids_u16',
            layout={'names':names,'descriptions':descriptions}))
    if not rocky_payload._stat_owner(rom) or rocky_payload.validate(project):
        raise RomError('Mega Pyroar requires the complete Fire Mane attacking-stat owner')


def _latest_dependencies(rom):
    from . import native_booster_protection,native_snowscape,spicy_spray
    names,descriptions=rom.pointer(0x1C0),rom.pointer(0x1C4)
    for ability,name in ((384,'辣椒喷发'),(156,'魔法镜'),(215,'飞出的内在物'),(117,'降雪'),
                         (22,'威吓'),(36,'复制'),(164,'电气制造者'),(99,'无防守')):
        if decode_text(rom.read(names+13*ability,13))!=name:
            raise RomError('Mega latest batch native ability identity differs')
    project=SimpleNamespace(rom=rom,ability_addition=SimpleNamespace(record_width='added_ids_u16',
        layout={'names':names,'descriptions':descriptions}))
    if (tuple(rom.read(site,len(raw)) for site,raw in zip(spicy_spray.HOOKS,spicy_spray.BEFORE))==spicy_spray.BEFORE
            or spicy_spray.validate(project)):
        raise RomError('Mega Scovillain requires the complete Spicy Spray owner')
    native_snowscape._owner(rom)
    if not native_snowscape.approved_references(rom):
        raise RomError('Mega Froslass requires the complete modern snow owner')
    native_booster_protection._owner(rom)


def _dependencies(rom):
    _source(rom)
    view = _NativeView(rom)
    for start,end in NATIVE:
        current = view.read(start,end-start)
        if start == 0x1D6ADD4 and current != rom.source[start:end]:
            from .native_terastal_selection import selector_view
            current = selector_view(rom)
        if start == 0x1D5B904 and current != rom.source[start:end]:
            from . import champions_speed_swap
            before = champions_speed_swap.effective_commit(rom)
            current = before + current[len(before):]
        if start == 0x1F03AB8 and current != rom.source[start:end]:
            from . import native_oinkologne_form as oinkologne
            current = oinkologne.stat_calculator_view(rom)
        if current!=rom.source[start:end]:
            raise RomError(f'Mega Feraligatr native engine differs at {start:#x}')
    if rom.pointer(0x6D140)!=rom.pointer(0x1D0020C):
        raise RomError('Mega Feraligatr native evolution consumers use different tables')
    project = SimpleNamespace(rom=rom,adapter=SimpleNamespace(ability_count=383),
        ability_addition=SimpleNamespace(record_width='added_ids_u16',
            layout={'names':rom.pointer(0x1C0),'descriptions':rom.pointer(0x1C4)}))
    if rom.read(dragonize.HOOK,4)==dragonize.BEFORE or dragonize.validate(project):
        raise RomError('Mega Feraligatr requires the complete existing Dragonize ability')


def authorize(rom):
    _source(rom)
    for key,site in HOOKS.items():
        if not rom._writable(site,site+len(BEFORE[key])):
            rom.authorize(site,site+len(BEFORE[key]),'Native Mega Feraligatr battle projection')
    if not rom._writable(REVERT_SITE,REVERT_SITE+len(REVERT_AFTER)):
        rom.authorize(REVERT_SITE,REVERT_SITE+len(REVERT_AFTER),'Native same-species Mega reversion')
    for key,site in PROTEAN_HOOKS.items():
        if not rom._writable(site,site+len(PROTEAN_BEFORE[key])):
            rom.authorize(site,site+len(PROTEAN_BEFORE[key]),'Native Protean and Libero entry limit')
    if not rom._writable(PYROAR_SITE,PYROAR_SITE+len(PYROAR_BEFORE)):
        rom.authorize(PYROAR_SITE,PYROAR_SITE+len(PYROAR_BEFORE),'Exact native Pyroar shared-stone comparison')
    if not rom._writable(PYROAR_FD_SITE,PYROAR_FD_SITE+len(PYROAR_FD_BEFORE)):
        rom.authorize(PYROAR_FD_SITE,PYROAR_FD_SITE+len(PYROAR_FD_BEFORE),'Native Pyroar comparison FD landing')


@rom_proof
def _owner(rom):
    from .next103_mega_validation import legacy_view

    rom = legacy_view(rom)
    start = rom.pointer(HOOKS['commit']+6)-1
    offset = start+len(commit_code(0))
    magic=rom.read(offset,len(MAGIC))
    versions={MAGIC:(PARTS,DIRECTORY),MAGIC_V2:(PARTS_V2,DIRECTORY_V2),
              MAGIC_V3:(PARTS_V3,DIRECTORY_V3),MAGIC_V4:(PARTS_V4,DIRECTORY_V4),
              MAGIC_V5:(PARTS_V5,DIRECTORY_V5),MAGIC_V6:(PARTS_V6,DIRECTORY_V6),
              MAGIC_V7:(PARTS_V7,DIRECTORY_V7),MAGIC_V8:(PARTS_V8,DIRECTORY_V8),
              MAGIC_V9:(PARTS_V9,DIRECTORY_V9)}
    if magic not in versions:
        raise RomError('Mega Feraligatr runtime directory differs')
    parts,directory=versions[magic]
    directory_start=rom.pointer(offset+len(MAGIC)) if magic in (MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9) else offset+len(MAGIC)
    at = dict(zip(parts,directory.unpack(rom.read(directory_start,directory.size))))
    if magic in (MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9) and at['directory']!=GBA_BASE+directory_start:
        raise RomError('Mega Champions batch external directory identity differs')
    if at['commit']!=GBA_BASE+start or len(set(at.values()))!=len(parts):
        raise RomError('Mega Feraligatr runtime identities differ')
    if rom.read(REVERT_SITE,len(REVERT_AFTER))!=(REVERT_AFTER if magic in (MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9) else REVERT_BEFORE):
        raise RomError('Mega native reversion does not match its complete runtime version')
    for key,site in PROTEAN_HOOKS.items():
        expected=hook(key,at[key]) if magic in (MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9) else PROTEAN_BEFORE[key]
        actual=rom.read(site,len(expected))
        accepted=(expected,protean_switch_fixed_hook(at[key])) if key=='protean_switch' and magic in (MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9) else (expected,)
        if actual not in accepted:
            raise RomError('Mega Protean dispatch does not match its complete runtime version')
    payloads=programs(at, compact=is_compact(rom))
    if magic==MAGIC_V9:
        from . import native_mega_next86, native_mega_tatsugiri
        extension = native_mega_next86.profile_owner(rom,at,payloads)
        if extension:
            payloads.update(extension)
        else:
            payloads['profile_latest'],description=native_mega_tatsugiri.profile_owner(rom,at,payloads['profile_latest'])
            if description:at['tatsugiri_text']=description
    for key,data in payloads.items():
        pos = at[key]-GBA_BASE
        if pos<0 or pos&3 or (pos,pos+len(data)) not in rom.allocations:
            raise RomError(f'Mega Feraligatr complete owned {key} differs')
        actual = rom.read(pos, len(data))
        if actual != data:
            if (key == 'profile_more' and actual == data[:FALINKS_ABILITY_OFFSET] + FALINKS_DEFIANT
                    + data[FALINKS_ABILITY_OFFSET+2:]):
                continue
            from .native_mega_profile_art import DESCRIPTION_KEYS, description_payload
            if key not in DESCRIPTION_KEYS or actual != description_payload(data):
                raise RomError(f'Mega Feraligatr complete owned {key} differs')
    expected_pyroar=pyroar_hook(at['pyroar_alias']) if magic in (MAGIC_V8,MAGIC_V9) else PYROAR_BEFORE
    if (rom.read(PYROAR_SITE,len(PYROAR_BEFORE))!=expected_pyroar
            or rom.read(PYROAR_FD_SITE,len(PYROAR_FD_BEFORE))!=(PYROAR_FD_AFTER if magic in (MAGIC_V8,MAGIC_V9) else PYROAR_FD_BEFORE)):
        raise RomError('Mega Pyroar shared-stone comparison does not match its complete runtime version')
    if any(rom.read(site,len(BEFORE[key]))!=hook(key,at[key]) for key,site in HOOKS.items()):
        raise RomError('Mega Feraligatr native dispatch differs')
    _dependencies(rom)
    _rows(rom,True)
    if magic in (MAGIC_V2,MAGIC_V3,MAGIC_V4,MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9):
        from . import native_mega_sol
        native_mega_sol._owner(rom)
        _meganium_rows(rom,True,at)
    else:
        table,_=item_layout(rom)
        if (rom.read(rom.pointer(0x1D0020C)+40*MEGANIUM,8)==MEGANIUM_EVOLUTION
                or rom.read(table+MEGANIUM_STONE*ITEM_STRIDE+40,4)==struct.pack('<I',MEGANIUM)):
            raise RomError('Mega Meganium data is present without its complete V2 runtime')
    if magic in (MAGIC_V3,MAGIC_V4,MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9):
        _batch_dependencies(rom)
        _batch_rows(rom,True,at)
    else:
        table,_=item_layout(rom)
        for profile in BATCH_PROFILES:
            species,stone=profile['species'],profile['stone']
            if (rom.read(rom.pointer(0x1D0020C)+40*species,8)==struct.pack('<4H',0xFB,stone,species,0)
                    or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                raise RomError('Mega batch data is present without its complete V3 runtime')
    if magic in (MAGIC_V4,MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9):
        _extra_dependencies(rom)
        _batch_rows(rom,True,at,EXTRA_PROFILES)
    else:
        table,_=item_layout(rom)
        for profile in EXTRA_PROFILES:
            species,stone=profile['species'],profile['stone']
            if (rom.read(rom.pointer(0x1D0020C)+40*species,8)==struct.pack('<4H',0xFB,stone,species,0)
                    or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                raise RomError('Mega second batch data is present without its complete V4 runtime')
    if magic in (MAGIC_V5,MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9):
        _next_dependencies(rom)
        _batch_rows(rom,True,at,NEXT_PROFILES)
    else:
        table,_=item_layout(rom)
        for profile in NEXT_PROFILES:
            species,stone=profile['species'],profile['stone']
            if (rom.read(rom.pointer(0x1D0020C)+40*species,8)==struct.pack('<4H',0xFB,stone,species,0)
                    or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                raise RomError('Mega Champions batch data is present without its complete V5 runtime')
    if magic in (MAGIC_V6,MAGIC_V7,MAGIC_V8,MAGIC_V9):
        _protean_dependencies(rom)
        _batch_rows(rom,True,at,CHAMPIONS_PROFILES)
        descriptions=rom.pointer(0x1C4)
        if any(rom.pointer(descriptions+4*ability)!=at['protean_text']-GBA_BASE for ability in (80,336)):
            raise RomError('Protean and Libero Gen 9 descriptions differ')
    else:
        table,_=item_layout(rom)
        for profile in CHAMPIONS_PROFILES:
            species,stone=profile['species'],profile['stone']
            if (rom.read(rom.pointer(0x1D0020C)+40*species,8)==struct.pack('<4H',0xFB,stone,species,0)
                    or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                raise RomError('Mega Greninja data is present without its complete V6 runtime')
    if magic in (MAGIC_V7,MAGIC_V8,MAGIC_V9):
        _regulation_dependencies(rom)
        _batch_rows(rom,True,at,REGULATION_PROFILES)
    else:
        table,_=item_layout(rom)
        for profile in REGULATION_PROFILES:
            species,stone=profile['species'],profile['stone']
            if (rom.read(rom.pointer(0x1D0020C)+40*species,8)==struct.pack('<4H',0xFB,stone,species,0)
                    or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                raise RomError('Mega regulation batch data is present without its complete V7 runtime')
    if magic in (MAGIC_V8,MAGIC_V9):
        _roster_dependencies(rom)
        _batch_rows(rom,True,at,ROSTER_PROFILES)
    else:
        table,_=item_layout(rom)
        for profile in ROSTER_PROFILES:
            stone=profile['stone']
            for species in (profile['species'],*profile.get('aliases',())):
                if (rom.read(rom.pointer(0x1D0020C)+40*species,8)==struct.pack('<4H',0xFB,stone,species,0)
                        or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                    raise RomError('Mega roster batch data is present without its complete V8 runtime')
    if magic==MAGIC_V9:
        _latest_dependencies(rom)
        _batch_rows(rom,True,at,LATEST_PROFILES)
    else:
        table,_=item_layout(rom)
        for profile in LATEST_PROFILES:
            stone=profile['stone']
            for species in (profile['species'],*profile.get('aliases',())):
                evolution=rom.read(rom.pointer(0x1D0020C)+40*species,40)
                row=struct.pack('<4H',0xFB,stone,species,0)
                if (any(evolution[slot:slot+8]==row for slot in range(0,40,8))
                        or rom.read(table+stone*ITEM_STRIDE+40,4)==struct.pack('<I',species)):
                    raise RomError('Mega latest batch data is present without its complete V9 runtime')
    return at


def native_dependency_hooks(rom):
    if all(rom.read(site,len(BEFORE[key]))==BEFORE[key] for key,site in HOOKS.items()):
        return []
    at=_owner(rom)
    hooks=[(site,BEFORE[key]) for key,site in HOOKS.items()]
    if rom.read(REVERT_SITE,len(REVERT_AFTER))==REVERT_AFTER:hooks.append((REVERT_SITE,REVERT_BEFORE))
    if 'protean' in at:hooks.extend((site,PROTEAN_BEFORE[key]) for key,site in PROTEAN_HOOKS.items())
    if 'pyroar_alias' in at:hooks.extend(((PYROAR_SITE,PYROAR_BEFORE),(PYROAR_FD_SITE,PYROAR_FD_BEFORE)))
    return hooks


def repair_falinks_ability(project):
    rom = project.rom
    owner = _owner(rom)
    if 'profile_more' not in owner:
        raise RomError('Mega Falinks ability repair requires the installed native profile')
    at = owner['profile_more'] - GBA_BASE + FALINKS_ABILITY_OFFSET
    if (rom.read(at-4, 6) != struct.pack('<3H', 1171, 783, 4)
            or decode_text(rom.read(rom.pointer(0x1C0)+128*13, 13)) != '不服输'):
        raise RomError('Mega Falinks Battle Armor or the Defiant ability identity differs')
    with rom.transaction('Use Defiant for Mega Falinks'):
        rom.write(at, FALINKS_DEFIANT)
        _owner(rom)
    return {'species': 1171, 'stone': 783, 'before_ability': 4, 'after_ability': 128, 'offset': at}


def repair_protean_switch(project):
    """Repair the exact installed Protean switch jump without moving its owner."""
    rom=project.rom
    at=_owner(rom)
    if 'protean_switch' not in at:
        raise RomError('Protean switch repair requires its complete installed owner')
    site=PROTEAN_HOOKS['protean_switch']
    previous=hook('protean_switch',at['protean_switch'])
    fixed=protean_switch_fixed_hook(at['protean_switch'])
    if rom.read(site,len(previous))!=previous:
        raise RomError('Protean switch repair requires the exact previous jump')
    with rom.transaction('Preserve the species table during native switch-in'):
        rom.write(site,fixed)
        if _owner(rom)!=at:
            raise RomError('Protean switch repair changed its complete owner')
    return {'hook':site,'changed_bytes':2,'new_allocations':0}


def approved_item_target(rom,item,*,owner=None):
    from . import native_mega_next86, native_mega_tatsugiri

    if current_id(rom, item) != item:
        return None
    item = legacy_id(rom, item)
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES,*ROSTER_PROFILES,*LATEST_PROFILES,
              *native_mega_next86.PROFILES)
    if item not in (STONE,MEGANIUM_STONE,native_mega_tatsugiri.STONE,*(profile['stone'] for profile in profiles)):
        return None
    try:
        at=(owner or _owner)(rom)
        if item==STONE:return SPECIES
        if item==MEGANIUM_STONE:return MEGANIUM if 'find' in at else None
        if item==native_mega_tatsugiri.STONE:
            return native_mega_tatsugiri.SPECIES if 'tatsugiri_text' in at else None
        if 'excadrill_text' in at:
            for profile in profiles:
                if profile['stone']==item and profile['key'] in at:return profile['species']
        return None
    except (RomError,ValueError,struct.error):
        return None


def approved_references(rom):
    try:
        at = _owner(rom)
        result = {site+(6 if site&2 else 4):at[key]+1 for key,site in HOOKS.items()}
        targets = set(at.values())|{value+1 for value in at.values()}
        for key,data in programs(at, compact=is_compact(rom)).items():
            if key == 'find' and 'heatran_text' in at:
                continue
            for offset in range(0,len(data)-3,4):
                value = struct.unpack_from('<I',data,offset)[0]
                if value in targets:
                    result[at[key]-GBA_BASE+offset] = value
        if 'find' in at:
            table,_=item_layout(rom)
            result[table+MEGANIUM_STONE*ITEM_STRIDE+20]=at['meganium_text']
        if 'tatsugiri_text' in at:
            from . import native_mega_tatsugiri
            item,_=native_mega_tatsugiri._fields(rom)
            end=dict(rom.allocations)[at['profile_latest']-GBA_BASE]
            result.update({item+20:at['tatsugiri_text'],end-4:at['tatsugiri_text']})
        if 'heatran_text' in at:
            from .native_mega_next86 import approved_references as next86_references
            result.update(next86_references(rom,at))
        if 'excadrill_text' in at:
            for profile in (*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES,*ROSTER_PROFILES,*LATEST_PROFILES):
                if profile['key'] in at:
                    result[table+current_id(rom, profile['stone'])*ITEM_STRIDE+20]=at[profile['key']]
        if 'protean' in at:
            result.update({site+4:at[key]+1 for key,site in PROTEAN_HOOKS.items()})
            descriptions=rom.pointer(0x1C4)
            result.update({descriptions+4*ability:at['protean_text'] for ability in (80,336)})
        if 'pyroar_alias' in at:result[PYROAR_SITE+4]=at['pyroar_alias']+1
        return result
    except (RomError,ValueError,struct.error):
        return {}


def validate(project):
    rom = project.rom
    try:
        if all(rom.read(site,len(BEFORE[key]))==BEFORE[key] for key,site in HOOKS.items()):
            evolution = rom.pointer(0x1D0020C)
            if any(start==evolution for start,end in rom.allocations):
                _rows(rom,False,minimum_species=SOURCE_COUNT)
            return []
        _owner(rom)
        return []
    except (RomError,ValueError,struct.error) as error:
        return [{'severity':'error','message':'Mega Feraligatr: '+str(error)}]


def install(project):
    rom = project.rom
    authorize(rom)
    _dependencies(rom)
    table,evo = _rows(rom,False)
    if any(rom.read(site,len(BEFORE[key]))!=BEFORE[key] for key,site in HOOKS.items()):
        raise RomError('Mega Feraligatr hooks are already edited')
    sizes = {key:len(data) for key,data in programs(dict.fromkeys(PARTS,0)).items()}
    with rom.transaction('Use native Mega Feraligatr confirmation and battle-only statistics'):
        at = {key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
              for key in sorted(PARTS,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():
            rom.write(at[key]-GBA_BASE,data)
        for key,site in HOOKS.items():
            rom.write(site,hook(key,at[key]))
        rom.write(evo+40*SPECIES,EVOLUTION)
        rom.write(table+STONE*ITEM_STRIDE+40,struct.pack('<I',SPECIES))
        issues = validate(project)
        if issues:
            raise RomError(issues[0]['message'])
    return {'species':SPECIES,'stone':STONE,'ability':ABILITY,'addresses':at,
            'bytes':sum(sizes.values()),'largest_owner':max(sizes.values()),'extra_ram':0,
            'display':'existing Feraligatr appearance','weight':WEIGHT,
            'presentation':'original native Mega animation and messages',
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_meganium(project):
    """Upgrade the complete V1 owner into one native dual-profile runtime."""
    from . import native_mega_sol
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'find' in previous:
        raise RomError('Mega Meganium is already installed')
    native_mega_sol._owner(rom)
    table,evo=_meganium_rows(rom,False)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V2,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Extend native battle Mega profiles with Meganium'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V2,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in HOOKS.items():rom.write(site,hook(key,at[key]))
        row=table+MEGANIUM_STONE*ITEM_STRIDE
        rom.write(row,encode_text('大竺葵石',14))
        rom.write(row+18,b'\x8B')
        rom.write_pointer(row+20,at['meganium_text']-GBA_BASE)
        rom.write(row+40,struct.pack('<I',MEGANIUM))
        rom.write(evo+40*MEGANIUM,MEGANIUM_EVOLUTION)
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'species':[SPECIES,MEGANIUM],'stones':[STONE,MEGANIUM_STONE],
            'abilities':[ABILITY,MEGANIUM_ABILITY],'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(len(blob) for blob in old_programs.values()),'extra_ram':0,
            'largest_owner':max(sizes.values()),'display':'existing ordinary species appearances',
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch(project):
    """Extend the complete V2 owner with three existing ordinary species."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'find' not in previous or 'excadrill_text' in previous:
        raise RomError('Mega batch requires the complete dual-profile V2 runtime')
    _batch_dependencies(rom)
    table,evo=_batch_rows(rom,False)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V3,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Extend native Mega profiles with Excadrill, Emboar and Eelektross'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V3,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in HOOKS.items():rom.write(site,hook(key,at[key]))
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in BATCH_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            rom.write(row,encode_text(profile['name']+'石',14))
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
            rom.write(evo+40*profile['species'],struct.pack('<4H',0xFB,profile['stone'],profile['species'],0))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    return {'species':[SPECIES,MEGANIUM,*(profile['species'] for profile in BATCH_PROFILES)],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in BATCH_PROFILES)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in BATCH_PROFILES)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'display':'existing ordinary species appearances',
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch2(project):
    """Extend the complete V3 owner with six existing ordinary species."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'excadrill_text' not in previous or 'chandelure_text' in previous:
        raise RomError('Mega second batch requires the complete five-profile V3 runtime')
    _extra_dependencies(rom)
    table,evo=_batch_rows(rom,False,profiles=EXTRA_PROFILES)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V4,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Extend native Mega profiles with six additional existing species'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V4,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in HOOKS.items():rom.write(site,hook(key,at[key]))
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in BATCH_PROFILES:
            rom.write_pointer(table+profile['stone']*ITEM_STRIDE+20,at[profile['key']]-GBA_BASE)
        for profile in EXTRA_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            if 'stone_name' not in profile:rom.write(row,encode_text(profile['name']+'石',14))
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
            rom.write(evo+40*profile['species'],struct.pack('<4H',0xFB,profile['stone'],profile['species'],0))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES)
    return {'species':[SPECIES,MEGANIUM,*(profile['species'] for profile in profiles)],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in profiles)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in profiles)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'display':'existing ordinary species appearances',
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch3(project):
    """Extend the complete V4 owner with four confirmed Champions profiles."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'profile_extra' not in previous or 'baxcalibur_text' in previous:
        raise RomError('Mega Champions batch requires the complete eleven-profile V4 runtime')
    _next_dependencies(rom)
    table,evo=_batch_rows(rom,False,profiles=NEXT_PROFILES)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V5,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Extend native Mega profiles with four confirmed Champions forms'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V5,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in HOOKS.items():rom.write(site,hook(key,at[key]))
        rom.write(REVERT_SITE,REVERT_AFTER)
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in (*BATCH_PROFILES,*EXTRA_PROFILES):
            rom.write_pointer(table+profile['stone']*ITEM_STRIDE+20,at[profile['key']]-GBA_BASE)
        for profile in NEXT_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            if 'stone_name' not in profile:rom.write(row,encode_text(profile['name']+'石',14))
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
            rom.write(evo+40*profile['species'],struct.pack('<4H',0xFB,profile['stone'],profile['species'],0))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES)
    return {'species':[SPECIES,MEGANIUM,*(profile['species'] for profile in profiles)],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in profiles)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in profiles)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'display':'existing ordinary species appearances',
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch4(project):
    """Add Mega Greninja and reuse native Protean with the Gen 9 entry limit."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'baxcalibur_text' not in previous or 'protean' in previous:
        raise RomError('Mega Greninja requires the complete fifteen-profile V5 runtime')
    _protean_dependencies(rom)
    descriptions=rom.pointer(0x1C4)
    source_descriptions=struct.unpack_from('<I',rom.source,0x1C4)[0]-GBA_BASE
    if any(rom.read(descriptions+4*ability,4)!=rom.source[source_descriptions+4*ability:source_descriptions+4*ability+4]
           for ability in (80,336)):
        raise RomError('Protean and Libero original descriptions have already changed')
    table,evo=_batch_rows(rom,False,profiles=CHAMPIONS_PROFILES)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V6,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Add Mega Greninja and the native Gen 9 Protean entry limit'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V6,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in (*HOOKS.items(),*PROTEAN_HOOKS.items()):rom.write(site,hook(key,at[key]))
        for ability in (80,336):rom.write_pointer(descriptions+4*ability,at['protean_text']-GBA_BASE)
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in (*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES):
            rom.write_pointer(table+profile['stone']*ITEM_STRIDE+20,at[profile['key']]-GBA_BASE)
        for profile in CHAMPIONS_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
            rom.write(evo+40*profile['species'],struct.pack('<4H',0xFB,profile['stone'],profile['species'],0))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES)
    return {'species':[SPECIES,MEGANIUM,*(profile['species'] for profile in profiles)],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in profiles)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in profiles)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'protean_offset':PROTEAN_STATE,'protean_mask':15,
            'display':'existing ordinary species appearances',
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch5(project):
    """Add four official M-A/M-B Megas using the existing three native banks."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'protean' not in previous or 'skarmory_text' in previous:
        raise RomError('Mega regulation batch requires the complete sixteen-profile V6 runtime')
    _regulation_dependencies(rom)
    table,evo=_batch_rows(rom,False,profiles=REGULATION_PROFILES)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V7,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Add Mega Skarmory, Starmie, Barbaracle and Golurk'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V7,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in (*HOOKS.items(),*PROTEAN_HOOKS.items()):rom.write(site,hook(key,at[key]))
        descriptions=rom.pointer(0x1C4)
        for ability in (80,336):rom.write_pointer(descriptions+4*ability,at['protean_text']-GBA_BASE)
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in (*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES):
            rom.write_pointer(table+profile['stone']*ITEM_STRIDE+20,at[profile['key']]-GBA_BASE)
        for profile in REGULATION_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            rom.write(row,encode_text(profile['name']+'石',14))
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
            rom.write(evo+40*profile['species'],struct.pack('<4H',0xFB,profile['stone'],profile['species'],0))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES)
    return {'species':[SPECIES,MEGANIUM,*(profile['species'] for profile in profiles)],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in profiles)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in profiles)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'display':'existing ordinary species appearances',
            'official_regulations':['https://champions-news.pokemon-home.com/en/page/751.html',
                                    'https://champions-news.pokemon-home.com/en/page/776.html'],
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch6(project):
    """Add eight official Megas, including both Pyroar sexes with one stone."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'skarmory_text' not in previous or 'pyroar_alias' in previous:
        raise RomError('Mega roster batch requires the complete twenty-profile V7 runtime')
    _roster_dependencies(rom)
    table,evo=_batch_rows(rom,False,profiles=ROSTER_PROFILES)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V8,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Add eight official Mega forms and shared Pyroar stone'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V8,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in (*HOOKS.items(),*PROTEAN_HOOKS.items()):rom.write(site,hook(key,at[key]))
        rom.write(PYROAR_SITE,pyroar_hook(at['pyroar_alias']))
        rom.write(PYROAR_FD_SITE,PYROAR_FD_AFTER)
        descriptions=rom.pointer(0x1C4)
        for ability in (80,336):rom.write_pointer(descriptions+4*ability,at['protean_text']-GBA_BASE)
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in (*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES):
            rom.write_pointer(table+profile['stone']*ITEM_STRIDE+20,at[profile['key']]-GBA_BASE)
        for profile in ROSTER_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            rom.write(row,encode_text(profile['name']+'石',14))
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
            for species in (profile['species'],*profile.get('aliases',())):
                rom.write(evo+40*species,struct.pack('<4H',0xFB,profile['stone'],species,0))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES,*ROSTER_PROFILES)
    return {'species':[SPECIES,MEGANIUM,*(species for profile in profiles
                         for species in (profile['species'],*profile.get('aliases',())))],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in profiles)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in profiles)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'pyroar_stone_species':721,'pyroar_alias_species':999,
            'display':'existing ordinary species appearances',
            'official_regulations':['https://champions-news.pokemon-home.com/en/page/751.html',
                                    'https://champions-news.pokemon-home.com/en/page/776.html'],
            'transform_weight':'native base-species weight retained for transformed copies'}


def install_batch7(project):
    """Add the remaining supported M-A/M-B families and two Raichu stones."""
    rom=project.rom
    authorize(rom)
    previous=_owner(rom)
    if 'pyroar_alias' not in previous or 'scovillain_text' in previous:
        raise RomError('Mega latest batch requires the complete V8 runtime')
    _latest_dependencies(rom)
    table,evo=_batch_rows(rom,False,profiles=LATEST_PROFILES)
    sizes={key:len(data) for key,data in programs(dict.fromkeys(PARTS_V9,0)).items()}
    old_programs=programs(previous)
    with rom.transaction('Add eight official Mega forms and the Raichu X/Y held-stone selector'):
        for key,data in old_programs.items():
            start=previous[key]-GBA_BASE
            rom.release(start,start+len(data))
        at={key:GBA_BASE+_allocate_best(rom,sizes[key],0,len(rom.data))
            for key in sorted(PARTS_V9,key=sizes.get,reverse=True)}
        for key,data in programs(at).items():rom.write(at[key]-GBA_BASE,data)
        for key,site in (*HOOKS.items(),*PROTEAN_HOOKS.items()):rom.write(site,hook(key,at[key]))
        rom.write(PYROAR_SITE,pyroar_hook(at['pyroar_alias']))
        rom.write(PYROAR_FD_SITE,PYROAR_FD_AFTER)
        descriptions=rom.pointer(0x1C4)
        for ability in (80,336):rom.write_pointer(descriptions+4*ability,at['protean_text']-GBA_BASE)
        rom.write_pointer(table+MEGANIUM_STONE*ITEM_STRIDE+20,at['meganium_text']-GBA_BASE)
        for profile in (*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES,*ROSTER_PROFILES):
            rom.write_pointer(table+profile['stone']*ITEM_STRIDE+20,at[profile['key']]-GBA_BASE)
        for profile in LATEST_PROFILES:
            row=table+profile['stone']*ITEM_STRIDE
            if 'stone_name' not in profile:rom.write(row,encode_text(profile['name']+'石',14))
            rom.write(row+18,b'\x8B')
            rom.write_pointer(row+20,at[profile['key']]-GBA_BASE)
            rom.write(row+40,struct.pack('<I',profile['species']))
        species_ids=dict.fromkeys(species for profile in LATEST_PROFILES
                                  for species in (profile['species'],*profile.get('aliases',())))
        for species in species_ids:
            rows=b''.join(struct.pack('<4H',0xFB,profile['stone'],species,0)
                          for profile in LATEST_PROFILES
                          if species in (profile['species'],*profile.get('aliases',())))
            rom.write(evo+40*species,rows+bytes(40-len(rows)))
        issues=validate(project)
        if issues:raise RomError(issues[0]['message'])
    profiles=(*BATCH_PROFILES,*EXTRA_PROFILES,*NEXT_PROFILES,*CHAMPIONS_PROFILES,*REGULATION_PROFILES,*ROSTER_PROFILES,*LATEST_PROFILES)
    return {'species':[SPECIES,MEGANIUM,*(species for profile in profiles
                         for species in (profile['species'],*profile.get('aliases',())))],
            'stones':[STONE,MEGANIUM_STONE,*(profile['stone'] for profile in profiles)],
            'abilities':[ABILITY,MEGANIUM_ABILITY,*(profile['ability'] for profile in profiles)],
            'addresses':at,'bytes':sum(sizes.values()),
            'replaced_bytes':sum(map(len,old_programs.values())),'extra_ram':0,
            'largest_owner':max(sizes.values()),'raichu_stones':[1174,1175],
            'meowstic_stone_species':731,'meowstic_alias_species':964,
            'display':'existing ordinary species appearances',
            'official_regulations':['https://champions-news.pokemon-home.com/en/page/751.html',
                                    'https://champions-news.pokemon-home.com/en/page/776.html'],
            'transform_weight':'native base-species weight retained for transformed copies'}
