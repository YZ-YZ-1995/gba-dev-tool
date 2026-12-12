"""Draw pinned pictures for active same-species Mega profiles."""

from functools import lru_cache
from hashlib import sha256
import struct

from . import gen9_assets, native_mega_feraligatr as mega, native_ogerpon_mask_art as art
from . import native_ogerpon_mask_summary as summary, native_saved_form_art as saved
from .adapters import encode_text
from .native_mega_battle_art import selector_code
from .resources import decode_indexed_png, encode_4bpp_tiles
from .rom import GBA_BASE, RomError


FILES = ('front.png', 'back.png', 'normal.pal', 'shiny.pal')
# shortcut: shift within transparent margins, use form-specific native anchors for larger offsets.
PROFILES = {
    36: {
        'name': 'clefable', 'stone': 777, 'geometry': ('66050000', '760c0000'),
        'shifts': (-3, -3),
        'source': (
            'edfd422625af6f3eeef8fa3f2e28836bfe45775cae00469d9e487273ff6b18cf',
            '260f90dc51fa7561ce4f89155032f0bdad6500a52a2824a796a60728c4d59e03',
            '4e3b6dba2959a95c7a4279e453c6c219cd1630395a52d1296d4cc7e44c7f6860',
            'd1d492b7e531cec6dc5685ce2a076199880d9d0ba5afa522e6e1cf0e8f0f9e14',
        ),
        'decoded': (
            '0a0469bdd43277c63ce840f866babee9930981b2397bf8038265773b0594eaf3',
            'dffb052e1643eca656e01c735105810a4556b2b3af23e7771b506c2841e8fc1f',
            'c724b045593dad7a83799a529390af627eb1e2af96a76cfd600c9a39b2fdfe91',
            'c73e817441623ff7a6534501f9c81295596f98b8a31ed8a254360129baaf6e92',
        ),
    },
    71: {
        'name': 'victreebel', 'stone': 776, 'geometry': ('77040000', '87080000'),
        'shifts': (0, 0),
        'source': (
            'fbedef11254c3b1692ba16546761e7fa8ef9f966f091cd8a87b104cecd1aeb24',
            '90a6dda71a868fa647d0f9c9614a7468574335a0c70793543fe73d009fd66ff5',
            '8e32a122c923c0e35e48cdb60d7629b1a2d2290890cd4f1732f8c98c7084f9cb',
            '69f330397b19fb2f8944f9feba7621c11621b1a80fa4f435ec1fcb9273a10455',
        ),
        'decoded': (
            '076cccfd9a43824c4c46f53662d24898b9492443ee8d58c8b9b694878dad2028',
            '3eadf089bb42bf52fac68f1a53e55ceb8ad88080f678ebc17fead3a1fb39e9b7',
            '50b8ecbc98c46ea88fd333679043c8892ff18ecd3f031980e7bbc5b481261a2e',
            '4aad22f2358f2914023d3d12d6f6fa76a321ed625059939f60546cee6c77e4f0',
        ),
    },
    121: {
        'name': 'starmie', 'stone': 790, 'geometry': ('77070000', '850e0000'),
        'shifts': (0, 0),
        'source': (
            '42d4373f830ec3a7aa569dba6c99d10cf126b6db841ba8df9cfece290fba70f9',
            '6e59c6e7448f44f6c6f12b43b67a5363c427873ccaef0b6a61b4b5a11aa0fdb4',
            'c8a25b0a430e74ac2995afe78316923288d1a70abf275e5ba0686421f27088f3',
            '8ef9e876fef65a0017f427851d8aa1cce8c609a144bbfba7bb4e78ff8a312b56',
        ),
        'decoded': (
            'c802b895db405dbaf0b85d857f5b0701de467d29dcabdb2bb8844647150adc4d',
            '5b4b2546f268ace98956c58f49b30b2b3c88d08ff32cf2d818321340ac9fe83f',
            '458ab604c8a50f0ba479e7ce8ee4bea273b363ed081617d0cf61c0c1cbcc4f8c',
            '7d6d0da1f94537412afc7287d3e153ea6b556f2cf5d8a59b31706b61c654c342',
        ),
    },
    149: {
        'name': 'dragonite', 'stone': 1180, 'geometry': ('88010000', '87030000'),
        'shifts': (0, 0),
        'source': (
            'efab88ddbec58b5299ee01ba1745211e6b67abcf5fc54bafa8de44f2d257f7c9',
            '770df99a3e7e8caa53c93b4c5c0d5c0fa8c80d1ec2e6b372feba62dc06370209',
            'e672d88e74206fa057149b1231fb61f075a89ff78b0bb48f16c97e932d7b1e16',
            'af290c605f7652a03d494b6df14568dcb2e0624e9ae04746c8e357d6f8681e29',
        ),
        'decoded': (
            '7a243d7a5571dc3e5de5f06c66c869d31b67850f4bd5ccc2fd484f2fa46f5ca7',
            'b9e7f797dd93d9af916064e4ce03f7769178026ce9dffd8a5caf9759e26ff098',
            '6f5362818d80e0ef822c3503cbd3f7af0ece7553ab46c395754610616a2240f8',
            '0817d9bd9b55ca90c0b8de5c85f6cb39cf0667c4f084d82a189931c9935be56e',
        ),
    },
    154: {
        'name': 'meganium', 'stone': 799, 'geometry': ('88000000', '78040000'),
        'shifts': (0, 0),
        'source': (
            '97c99557a1a4e340e8c7f2e3c7d00700dd7f5aa9a5b8965dfbc7cc2fe34d3769',
            'd6ee04ba6aae1bd6599376419dfb11b07b8f1f6c4ab9127605df84f3c060fcf3',
            'fd2a9079d57b81bc574981d531cb9b0a316ac6aa59de57ac65b2a25225e8f3b9',
            'f519a64c6c9367d73b129bfc1aee52c2318439dd12883a3e9a38b56c3532d0ae',
        ),
        'decoded': (
            'ac41f8d18f9b229823b7f437ffa557b1a35cc66b746034cf06d85a36b12a69c1',
            '4758bca04b08f779da60576370acd40a097e5e81d1436f2c62725c8b571014d2',
            'f856c1367f7515aa9b82a63a5d0d07ab0d1d1651f3e75e319583d98fb725b107',
            '9aca58840ef2c1ac2095093ed973d3e2c249b37ced16c4292b4b95c3cb7333f1',
        ),
    },
    160: {
        'name': 'feraligatr', 'stone': 697, 'geometry': ('88020000', '88040000'),
        'shifts': (0, 0),
        'source': (
            '2ab7b24aeebcce9bbac5d0dd331500f6fd45aa125d9c931f0b8e997e6992f5c7',
            '998f9cf110b20d72c87561a59bdf5346794a03fed834a752054067355695c729',
            '7286e6fae26526aa5eeee078785d20d1a575f76c6082772903425c0b9b0d49e4',
            'f0c806ff22d8ea13fa40b74271ef0598fa5b285b57dc934c9b32cc8ae21afa0b',
        ),
        'decoded': (
            '727dc496bc160463036aadcc15d16a85ae0840e5bfaf5b48cf713ddce2c71f0c',
            '4dbb54fd1c690215c2bbf9dcfe631e39e452b2f368b82ba90e42ec32b318be16',
            '364ef96bc569f0ff56a0140f6d7769bb468ba4a1652efe67b0126741b208f318',
            'd7317feb6b72cab43b7097055584d2c05167d4229f20f65ae0367510f2545586',
        ),
    },
    227: {
        'name': 'skarmory', 'stone': 791, 'geometry': ('88040000', '87040000'),
        'shifts': (0, 0),
        'source': (
            '545bb918978f885308b4003e7329db1c2820534b46a15e06b9b9f82099b5b698',
            '0d585473619721b2c7310c5b3c4b228f118f646fb977be6dc38fc75d4baf84e7',
            'aa13e7d80e35b1bcdb0bad56d07822d8eea23e4e9f19d41607570d31b9e7a750',
            'ce1f83766e211343363615a339bd33385d3ac3003137b9c3d4878960ed37be02',
        ),
        'decoded': (
            '05fb004f3c8a34a53b0f1062ab6c9bb548ffb2b8be9e5e7aa8e00d8097cb82be',
            '94aafbb48abbc5f4fc283456d6be8d7289bf9b006020112202f2894f59a35b32',
            '820cec07edf960a589e196dbef9899f979bde0135fca7c7bd44ab838179975d6',
            '515a60d04fa191815f0a57cf4a9e24579dd59310acc331be45a9326f51e6be97',
        ),
    },
    411: {
        'name': 'chimecho', 'stone': 787, 'geometry': ('37060000', '470b0000'),
        'shifts': (0, -2),
        'source': (
            'e824ba62804c4c52447dbf5755c1339d5b4bef5f375113f33ef7a49ce44cfa80',
            'd3c2441ed9bf8ee788d7f0a2cc7f979732a65b506b7a1c26ebb1eb538208a277',
            '76bf1e1d309e1cf58aa9a6c13de0dc16e646508391ca8f8ecb4cfabcf524b7f0',
            'ebfb797feb442d9b1bd6a6f3bd05dd8ce3cf43938a34beb9daeb4de1b080dde5',
        ),
        'decoded': (
            'eab1027c9b4e1f25aefff2ba24661aa345bb0c90e0436ad797dfd447b6eda5ea',
            'a69403efa8b8df3101575f156a11d5d44403cbf3dc3336ace36bca782b0a2339',
            '26db80d561a46369b9aa2d9ce8a4620b690128fd719a686f462d7606c54de0dd',
            '2be8db3171b100998cd0dd13bd11996bc61aa47d1c59f9a7c24a1dc1d5df37f7',
        ),
    },
    451: {
        'name': 'staraptor', 'stone': 792, 'geometry': ('88020000', '88040000'),
        'shifts': (0, 0),
        'source': (
            'ca7986056016613c99324ebdd391d12ca3f2802e35cc5653ee2a10a8057ee2bc',
            '804f9d49dba33734f3623bbc52664927c7e1a24fd7afac677116284268064427',
            'f2a7d552c0da6391716b58fb062e93e5736c7bfbd076cd6d8c066d4684023e51',
            '269d8f8161d48d6b80c114f755db9c17e579d89d9fd567f0650566513ad49232',
        ),
        'decoded': (
            'c186e2ad60700d71a49c70916e0e121affc1407a0f7ef6e3d3522642af1b53b3',
            'e77b86220bd44fc68c8f063d39a98cda9a1c5491a3493b592cfa8580861b14ca',
            '6b672dfe406be9217de68c54645abd4a2cd4e60c46100b02e8303ddf56fd2718',
            '17fcf51da184f8f5f7b905ab4b2e8d3d2bd29e803d4ae8d515ade97129daafe9',
        ),
    },
    531: {
        'name': 'froslass', 'stone': 775, 'geometry': ('88050000', '88030000'),
        'shifts': (0, -2),
        'source': (
            'ca59a70befb784c7cae22dfb0200c9f0eed28c0b2f065f4f8df4e34f47e9cd47',
            'd5759dfdbb17ccf53b3af7c8c734a5d1374a15e73f00e26849921fdd63ea7b96',
            'b1e52d7092301894a14d5c58d063fe7a883ba141aa513f9179a46d0287b164d2',
            'a8199eaa529b68505cfc13e1d26a015667ab994870281ae5837002c507f1c750',
        ),
        'decoded': (
            '9734d9156745048fb2baca63c2e4683a3063a787e04e7ef9d8cb7672e52973c7',
            'fb200967ca6e13f9fdb70717ece66f70d93325b2e398231a370cdabbb366d9b5',
            '75196648e728f2a3c481ba2fc6bab873e7278c6e479da828b9580c93e2309077',
            '093b51484f63bd8506eaddf096c14484d204e669f8d8e0b2cdaface871d7adaa',
        ),
    },
    553: {
        'name': 'emboar', 'stone': 797, 'geometry': ('88010000', '88050000'),
        'shifts': (0, -2),
        'source': (
            '77be5ab99a208b36541ae94cb97dc837bba252c5e405554825b1356428d2a401',
            'dab80e9d20cee906ab1458c40715ed6dc4889c89633531de44aea132bd5f07e4',
            '96cdb00d5e86e8ae19747c2465f52369720fc6d6f0fa789dbc75519f66b0c426',
            'c058516ecdb3724fdef944b0192441487adcc084a6654bfa60cedc40b2f3483c',
        ),
        'decoded': (
            'd951d49b200f4843ad9f6cbc79be9337bf48553f1d8c2edf7a9e086baa0c2572',
            '16c1587602ee46c70d3918a50ac1fed1fd6948cdf458430244113cee141ba488',
            'c420fbf588b872bf960306de6ce7cbb30ef207449c18cfd85ac8625aef36a403',
            'bc3dd14f1f923f5a9f83860acfe22316307377a68f163f4d0a9d86edcdf3e7d3',
        ),
    },
    583: {
        'name': 'excadrill', 'stone': 798, 'geometry': ('88030000', '880d0000'),
        # Both frames reach the top edge, so keep their pixels at the native anchors.
        'shifts': (0, 0),
        'source': (
            'f350f7cca287b3b9c3cbd1f1713afe46844a0e664ec161a78c5c3dd6d2a2e111',
            '43447eb2da89ceb307669b78a219c4bd6865266f2b9631c5c2a893094e6832e2',
            'ac75e6e5f50d1e997b19da5ff5f070612eda63e29aa632125bc3747c7957fcec',
            '79a54ea2af9c6913d21f24930f49896dc3a8706a0e5f837806012d52cc9da06d',
        ),
        'decoded': (
            'f75b40c3d9e0f15834ecfe24142c8dcda115538640cc3c30a6ed8bd57e43d9c5',
            'cd3c37773b29eb0c2be771eb90f9be256bd1490a83a5ecd41c33c3501f17968c',
            '039a99c7e3f155f87642ff392af509dc83566be0c4196f377b77a130219ba34f',
            '46ae3dedf5345912bbb0dc05a41d54590ad725a169b0e11e6026f7e21303c09b',
        ),
    },
    598: {
        'name': 'scolipede', 'stone': 794, 'geometry': ('88000000', '88060000'),
        'shifts': (0, 0),
        'source': (
            'a90029c7a5caab96ed879f3d82e1b1196ba6943bad985c37cf385e576a6c411e',
            '04ef3ce105d2da2cb8938b31d1a74d40ef935c7ce65f794621e6de3decd81ee9',
            '9b5026e32f00b8480388bc053c0fc4612bb7f05e71b84639c898edfb4bbf4163',
            'fc27e0d1150693907d0222b8a8e572f587f1e183db688ca87b1ee56df7f8705e',
        ),
        'decoded': (
            'd09fa3ac55ca1b190fe08407b038f73c31e104cf038d94166b3684ac66096fff',
            '8235ac1999e711f82bbed9b6e9489da17132209da6cb9e93598c0b6f3ee35984',
            '7cc5221868c11c7b9430eeafb36658dce68c51ff0f1ec7218c85000ebbbc9f56',
            'cae7dcd930b08cf01477b34102d87eb05d8f9d4aa1574f6a07d5ce2fa3885f15',
        ),
    },
    613: {
        'name': 'scrafty', 'stone': 774, 'geometry': ('88070000', '88070000'),
        # Preserve the native anchor and shift within the source's transparent margin.
        'shifts': (-2, -2),
        'source': (
            '9fbfb9be96a7e0b27fcaf2f423d9300ee319222f7629e098e611c6784b001a58',
            '56beffbc108fafde6916f627a09283787952939e2ef597814a898cc335469f64',
            'e2c567887b45012179dd8b4c4311f9f3681b0e200dcd4c112261cfbbb7b41d07',
            'db897004144e09e99373051c2dfa483652ca7ac506345f8796142a58fa383405',
        ),
        'decoded': (
            'fc0a7fea2eef1d4e8bfb64cbd96ceaebbb8164fa116e8eac5caf536652006ede',
            '6cd170c3fd6fe8b4101fcd872b23ee0f41bef80244c68fdaf6c33ea001c71c6e',
            '8a0f04506ff03cef44a755d5f8f07192d145debff20351f60e11a9bb39cb6fee',
            'f65f52f60fbdf20663411c426fcef7299e3ae4e128fcf4fd38ba888eca730af2',
        ),
    },
    657: {
        'name': 'eelektross', 'stone': 796, 'geometry': ('88060000', '88020000'),
        'shifts': (0, 0),
        'source': (
            '816953ac83a7ca9b3158358ad423739572a7bd2f927c5bd489b38efbfe3fad9d',
            '520768f02b5c78836de5266d11dd522fb86028bccc1ff13c973cf86152d3a17e',
            '6305c40b017d35c2c3029c439d2840eea4f5ca21b17e6ac7e1e235594b58dcd0',
            'abf5f934743b3fd15ff75d1a61803d4e9a9c55e4d4d61a3ae782de5da7cc220a',
        ),
        'decoded': (
            '6092979c1e0998f52ab57fd5f663e39f41b85cc2a3a9a393565d17d6103c4907',
            'fca0b0caa2d2baf74d791a0bc85ea6ff98f53554ac8f586a641c5e28f393235c',
            'e86173ca9c9492a2fcc39026cd9880669c77bf700835833ec7d505da69fef39d',
            'b6e79cfb18b0f7452a3221b60283a6dde680eccab87cf5c5dd8172dbcd3ae02c',
        ),
    },
    662: {
        'name': 'chandelure', 'stone': 795, 'geometry': ('88000000', '88020000'),
        'shifts': (0, 0),
        'source': (
            'f7dc276147de69061b3d7151a5f652025d2cb0ad7ea22b439e54a6e475f713df',
            '5d8c8844ccf2de21c413f6277a3793700a2da1935283b1ca883b685c3a3eb04c',
            'ceaf1184767dd739f4de555d714b20246cbf5be972fe90e2ca52b5a167b44858',
            'f7fbbcd47a8893359a45577def6229efffe13283f85b107f3340a1569cf7fd6d',
        ),
        'decoded': (
            '9309476cb61de376aefb191fe8051ef3ae9a3afe9bd4227b4f392541a988cb41',
            '27878e303a1726f1423da3ba163552ef8de44609c85d1c4c8187ab5249e21522',
            '6d6a91d1d496a16b38e4cccedfd45fff38e441ab7735a39ee8a26757c2eaf4c1',
            '55d1f30d322cfcf373f9d527eefadc00b135fcfb92763b635c9364b01a7e5238',
        ),
    },
    676: {
        'name': 'golurk', 'stone': 788, 'geometry': ('88000000', '88090000'),
        'shifts': (0, 0),
        'source': (
            '3eede9da0fbfa1c73f84983989627583c1882cea289b27d2b0d93864c3df87b2',
            '20a37a884e8bb8e033dc3fafef2b83f72e242aa2107da23eca968ef81e9903a4',
            '0516210fb4ede914a2f10f2928cf2c960e7f51e5008f437dc6239e1635e8e597',
            '9a5e2c9a1374966239ba6d2877873e2ffdaf294414decf4ec89889e5d72b3458',
        ),
        'decoded': (
            'ff2511d35b714b354f80d7706a50b2fff51c599d31f960d364695a25dfd9034a',
            'bca7f79d3bf3931ef7e9e21e903bf6f366aa060e7fa937b49009d9e4a8147826',
            '02db7811ee9396c5aa5b171752d9e58fd83cbd40c02e5980035facb8ac9495b4',
            '93656300146e88c5b5acb32d0a2ba499a7584e57154d0ae5bbdde2d1ac59bad5',
        ),
    },
    705: {
        'name': 'chesnaught', 'stone': 1176, 'geometry': ('88040000', '880d0000'),
        'shifts': (-2, -3),
        'source': (
            '948a0e36927be728b703a781f58b9467d3322c975442976a099115c60adaf3fa',
            '7fb995fe3927e9ad3688ca80736f8da3c03f363a0a65d3dcaf7bab3264a1a5e7',
            '1f639f61b1d001e4b181e1c27c56e6b20fda1abd59e7edf3c0563387d5ccf0aa',
            'dad1e4c58b62398fd1c3aafe05bc2cc94e328d3e3167e78caa2f9007e9e1449e',
        ),
        'decoded': (
            'd548bff3d580b3467ffd39862487f846bc940326eef72fc1c8c8ac3d213f1414',
            'dcca57b7b71abd7a8086442b48f584a917efbf5163d1033c965bb02b61911782',
            'e1e1c60c876963cd5e1562afa192984487a565a29d113f25b30d39d96b07076a',
            'b853b7209ca97644397b183c32159c1021f57d7e56b88d7fa498cea81e1bb934',
        ),
    },
    708: {
        'name': 'delphox', 'stone': 1177, 'geometry': ('88000000', '88050000'),
        'shifts': (0, -1),
        'source': (
            'f15fc229f8262c5928743126b83f95521d1b6e8b5d480ea15e392d901004a7b5',
            '38006c5652a242993ae47b869cce7591a378598617f4758a5f0c9df93da5addf',
            '230181c3ce9aa20fc3d561a958d827c4b879408e5dcdd0ece27834aca9d39403',
            '5df362035bc58a48570f588904ce251758b5d3a4dc569f8a979a1973233be325',
        ),
        'decoded': (
            '517098a9f643cc2a615c90bcc04a6d4a84baf142daa06b778c9d17db0fbd9573',
            'df7e3010c2125c765e505e17b47da686e79318f15dd3410b5daa253ea27d0a75',
            '1ccc2f99e669c201aaeec89c175830c6e853718bd5d29a639d0337ed43560c4f',
            'cca3db4fe89ce490d1ffedd58250124b851d90a22b9e2367000c9c7ced7fd188',
        ),
    },
    711: {
        'name': 'greninja', 'stone': 1178, 'geometry': ('88000000', '88080000'),
        'shifts': (0, 3),
        'source': (
            '9d77b134b1b4dc7eabe3e7931c21c5ae91bc171e256c46fbb9dc0a0d812c3c25',
            '51347413e81ae9565b7a7a03a85d6502525552f57f67c274f995b5f4ad93095d',
            'f29bcaf0d7463b78e7f00c913518015a60dbf9f9122a666b6f910766045ef2bd',
            'fe6e65c69aad18e2a2809eb8f7643151b3f2d04f680cbc3d32e623b4d2ae534e',
        ),
        'decoded': (
            '19fc7455c727732f201fbf55870f288b9b39af327dfd5e6f1f165905b87e2793',
            '903c51113e79df2930116fe16f5c84613fe5a61d7c5ba537127e1fb602b2fa36',
            'e9b8f27c47beae9e1caa8738eb31e07cae8bef33859a35f5638aff07fab152ff',
            'ce5837d0fbe5fae8bdf4f9d2caded0d324432254660db2dc748eafc18facb900',
        ),
    },
    721: {
        'name': 'pyroar', 'stone': 780, 'geometry': ('88030000', '88050000'),
        'alias': 999, 'alias_geometry': ('45030000', '64070000'),
        # Both native back anchors are one pixel from the shared Mega anchor.
        'shifts': (0, 0),
        'source': (
            '04411ca4586754a0a82915262c11c7bc0591ba4ab34619943293552cb9dc5ff8',
            'c510f7ec1cbada3f0e8ad020a0e18848872ce3f118c129a9cb80d5d7ece62917',
            'e544784a99dac19c88d2a8927c4ce5d97dde8aacd1930061f57bae4e24d55ace',
            'a58531992793cd53917147825f7196e5442f1b2279373b8e24fecdcb5bc21972',
        ),
        'decoded': (
            '10299d9089aed1587e16f368781bfbb993c01d55af8990058b717b76ceac6674',
            '838ee7f297b6b00a9f9f3c1fdc6ff83e116cdbd81713e3905b742a19e90ffa60',
            'fad3ad45bfe89847c50c7add6beb7972c7121ae1e99f9278de6114f7c24a03a3',
            '766a17fc11fe955fcc4938c1b7409df53bc9d7a05f04e14e3805079e8961dc7f',
        ),
    },
    731: {
        'name': 'meowstic', 'stone': 773, 'geometry': ('88060000', '880b0000'),
        'alias': 964, 'alias_geometry': ('45050000', '64070000'),
        'shifts': (0, -3),
        'source': (
            'a026fd2321339615e58294f4e984d1eda917fb6bc4d174379fc2863db7d84f9b',
            '3a902c274d64302b60fdb9428e625a16b98a5babe3d09fbeb2de18bbbfd62c39',
            '2c1f8a234ef9cc31ee6c1ee7a943df8cab679bded42ef6b483bbb14cde4af9dd',
            'e80b4791392a63ec5de33e54258d1a68a459f52cb90e3deac73a5d07262aac45',
        ),
        'decoded': (
            '57dc2441321d17111ec38e2c18808d64ef3d415d8df4d00670dbfd0afb1f2984',
            'c05a115c195850b57e0512fc8fb3882875188b1ebb0bd94929a39dcf3decf39f',
            '55ea8cbddb7139e3b1f433cab474e8980b0aa7f19545910d63b051e0373bc437',
            '05c13fc0f3214ab09d93b960292507d402e9d4f8c967ecfaadd2ca5557737ce9',
        ),
    },
    740: {
        'name': 'malamar', 'stone': 793, 'geometry': ('88020000', '880a0000'),
        'shifts': (0, -2),
        'source': (
            '13ab87484578133d2cd5fe0eb560c16ed5c77d87ef386d6988678dab5cc2acf9',
            '4abc5da9f3efbd2423f2a0e40417e89736fc58f1401866bfe6265e0ffb9623c2',
            'e8342cdfa69dc3c131aa4e4a5b0ec4e85b96919c48228e677d48c83e323c8963',
            '387a58484adb1bb75553056d15a7954f1ca8b29a78d59aae0f329211fe75f2d1',
        ),
        'decoded': (
            '32336cd3b571e2ea5c77efa73b46ea817019fc15ff6a300699906d2964cf5efe',
            'f62e8cd4e264f94eb23b82bcea020f7d68ea3b1c2966a980cd2c7e1b809c6a6a',
            '95e17b295f229a033ba5749513e0bb90e859ad90d9d3d8e3debe797dd6913ad3',
            '5f0e7000ce39adc78a1a4fd83c442c4869de86cfed3216d58e09ed78b9515e7e',
        ),
    },
    742: {
        'name': 'barbaracle', 'stone': 789, 'geometry': ('88020000', '88020000'),
        'shifts': (0, 0),
        'source': (
            '258880bf9786060c76338440751687fbe902e6e3d5d3e11f8dbce4a91cb9f613',
            '3f955c380d35fcb456d964f234ed927a22673ee8c4c2db3da50768d4448d3ad7',
            'aa98d3d13aa0c32d7b177117d437167887bea0a2232d610f725d080563e4e1e3',
            '14dff1f7529a3caf3d3fe865b6c788702831995fba4be9d0c3dadbc8d2a044d7',
        ),
        'decoded': (
            '30816764d580a5ddc33e85f66c6e13922db521784bcb66f55285ccea13aee188',
            'a5fd407ac264bc4cd92b2809dc3f0b56e2d90c8d94ddb4c3b953929a11c5366e',
            'a310515568898d405d50a291c11769d6e11de687eb37dacdbcd625aa5575347c',
            '63b5de1869e4e9e34aae023838b82d8cfad97fd3ee92c2765aa855ba25fbcafe',
        ),
    },
    744: {
        'name': 'dragalge', 'stone': 782, 'geometry': ('88000000', '88020000'),
        'shifts': (0, 0),
        'source': (
            '56baaa3043ab5d7c652e1a5e8157dff02491aac388df430cc0a7216d409f11d4',
            'ae48270cbf19594f771cb2ecae120da385cb0a3213cdb489f6070a8b9ef26e25',
            'be164c83d89c6b10ffe7c95adfedaed4d9410810bef447e7c5edd0b954435097',
            '2c29b48743c9df7cd02548ac7c322d7a494600695dea1c46a47313472308ee09',
        ),
        'decoded': (
            '7c7b42e595d8808499b6384e50dbd5f13e82072e8bb9f5cba1122d69e1481c56',
            'd15d7cde1ae6ff50ab7aee1f79c28dcf21f3ee6352b33dedf503779666e40e77',
            '524929a3679a5ede29aeb288f9bf661e4ff7b091fec110e99e19b7034ff242e1',
            '8574f146722dfbe106074bfdaf5ad8c3fbde449a68544d95a61a62783b832a3e',
        ),
    },
    754: {
        'name': 'hawlucha', 'stone': 786, 'geometry': ('880a0000', '880c0000'),
        'shifts': (-3, -4),
        'source': (
            '9e52b0e5bc00579d293d3faaa15f14dd9d2fcfec7060922b3684021139c10f16',
            'b52b16570b59f1b2eefdf91c23701aa70f960f151c7a6df3af828262e999d842',
            'a4f5163b7a8ef7ce53f3f19fd5b0b169612506e5f8243c147f29896ac3328250',
            '1b5e9e750506c7854fe19dbbb0cecb0c39974dbabe830d4d0db8dcfd0a5595ed',
        ),
        'decoded': (
            'a9eb544a031ba6d6e3576fd3e36e46c2f57e8a36420dc61096b4f598f539dc24',
            '5648c8bf80c75e2af56c9b32ad42d6567519901305737794ef86fe75cc5a9f96',
            'd2860618cd86014ee70fbdd1ba2f0e8193a488ae766c08cabccc7936cac3e022',
            'd8148034a98f1a34bdccec45cf472eb4c2607d18787308ca12162de0f386b86d',
        ),
    },
    793: {
        'name': 'crabominable', 'stone': 785, 'geometry': ('45010000', '64060000'),
        'shifts': (0, 0),
        'source': (
            '2702f4fea153820de97d0d123c9b895ba8ef28ceacc220f0c6aa946deb12086e',
            '9b556a1aad479d8b0b9c118b15fd48aedaec1fa9e5923b8c6c5c94b6ac8030b3',
            '78a79dec1523936cb1e40510c8b61fcb38c88307b82803b2adaef9fa5b5db337',
            'ad34ae002d3ebf01dcd1d22136f99b24dd33d0e28094959a9e00951c6ba5582b',
        ),
        'decoded': (
            '230a51b925acfaffea47a1aa172034c793843bb55080e9e753c8c4bcb5dfde91',
            '97ec73ea405b9a99ab0036a23a6ded837da44fa91dc44748e1e3bb2e15874a18',
            '736b0258765c4107851d669039082d2316a462000e9d53bf25f628596753e8f9',
            'a96cf1ea7212faf5e7376568eebc77be12827e0a45bc5e094104fc5f2b89ec52',
        ),
    },
    833: {
        'name': 'drampa', 'stone': 784, 'geometry': ('45020000', '64070000'),
        'shifts': (0, -2),
        'source': (
            '482ec285c4b792d85d78ee4a201651b7d243455094652be95ad337f23b78e009',
            '9741c3ba1c1f5b21349b0ebb90a1ff4b24e81884f51dcc99d34914dfe56a4f2d',
            'b6fa7b494dde8f44d0ae69fbec1755d774fd2d5efd4614397de998d156321198',
            '0b7f9197282da997f9fc76a5dbbebff14636a7f678c532b3e26bae0cfa26e226',
        ),
        'decoded': (
            '284e7558b9f0af4f1b32536845b5110f9019b12862d7077fdf75f6c94aff59a6',
            '8efa20a4c84701f4a441c304bac662b6fb5dcf8a40e0718bb29e215efb06df88',
            'eb3081668f45813c1065744d43cbbb66012de7589d5ff39e0c6aae68b63b075a',
            'e528e077eb567e0ac84dc2e6b488326d7f86b3535134bb30fad16151be6e8d90',
        ),
    },
    1001: {
        'name': 'floette', 'stone': 1179, 'geometry': ('45000000', '64040000'),
        'shifts': (0, 2),
        'source': (
            'f289d3a44c36fe0d16bb19891d35b3d7c5030edaf64b64ef9305bc6c5ffe3309',
            'cdafce8c73016801e46c025237292711af8eb800c32ab358d18c2055a5dd5687',
            '76ec81dae18a306be2a48975a0d8fd30f2460d2231e927282ccaf4238839fed1',
            '53393b8993c6ca98c4e11250d75512bb4a29338010d4cf0bd70b8d30094f3566',
        ),
        'decoded': (
            'a013994a74abe0a73f98487d59106ce9065bfc39b32d640a688f72dda9a83649',
            '6da4b0008085fd122edc60720774f82facb2adc2c73978097562aaa8e2728d19',
            '0cd8496ca741a6d69e8d519d61cba9504b5b2c20bb6d1d5dcca69ccee1a12b72',
            '6154b928d10769c32ddf7c7c10d6f0b545f165b8d1e6f2d86a5febb8570db4da',
        ),
    },
    1171: {
        'name': 'falinks', 'stone': 783, 'geometry': ('45070000', '64100000'),
        'shifts': (0, -13),
        'source': (
            '96d3010c87020e889b245061dc53efec2f544fde24b1a330c2ca13c2e36d45ab',
            '9f100d498f9043b80cff31ea2fb63cebb61cb6ddb2952d14cac38eb3a9590523',
            '70e13f72345e814c97d554c7aec311d4a321d9236690f46951b72cb9ca5d6e46',
            'ebc8a80d4dbb3be4823b72712babd80543748e619a3ab75c01eec53450a142f2',
        ),
        'decoded': (
            'a7194b5cfa2cdcf11597352b3d2fa45fa30ee2e070d5c669a2c9996bea62c37f',
            '47eb479f6818982bf2d178b7d4a34be52af69515e168c2787a7968aabb5170b6',
            'b06b6f7ca12e3e2d20be7533be8f192a1217cc2b0c6ea92f0280c4496192df83',
            '844ec3244419ad1f1701c476c4e6b761eccd8da27833b47f3876f2c5ddac40c4',
        ),
    },
    1246: {
        'name': 'scovillain', 'stone': 778, 'geometry': ('88030000', '88080000'),
        'shifts': (-1, 0),
        'source': (
            '13db0bbbd604a06f4d616bcb6ec76128a86d330ab181b0c04a4f4f432bcb39f3',
            '51e406df6a9a28fd68da57e1709f83573437ad6392cb10ccaa5e0b51cf302561',
            '276ee145be3f85c13d50a4433d1109339d2fddde20512ca77b68c701a6536cbe',
            '13467360a1758a88fc25e057088c39ae486c900443b8ba4587717f559f9c9e16',
        ),
        'decoded': (
            '238b158c09efd10678d4c8f20c3b5c277c49dadee1aab0bb5633d10b9f775708',
            'a82401bb2172c5e76c9af7af20eba2d323a8c69989d43bbb92f13b0920a7b77a',
            '6380128a035d3bea117818f805aea8b9551b2317284dc058b2d00f41620c149d',
            '0079f4d1a8d85d334574fcc6d7a5dba380d4b972157c1517eee4cbb6f0fccb07',
        ),
    },
    821: {
        'name': 'golisopod', 'stone': 1184, 'geometry': ('45000000', '640a0000'),
        # Move the back picture up to the last transparent row under the native anchor.
        'shifts': (0, -5),
        'source': (
            '15c7c7f09183db8f98ebd9da64fecc9b48c4b9dc8858b8d29a016d7a098c7bd3',
            '74233c903c6c522127739e4952d3ad19a4c7c9e3acec8ecf0f8b88269f426195',
            '4e5b3e05aee0636219955e645a547349bf069d9ed6ecab8fbe6d5f4c429a8373',
            'be071b4ef6f697f828883ac33bc25ce8981afa670c829322cc21178347440719',
        ),
        'decoded': (
            '307483e510be7a9b4c17d05f0be5924451985cbad7816380b2614ae054ab9326',
            '1862e49dd5a677fe2939a90103f9eb2c5d408624113944411c3736b0843deb9a',
            'cacde0cd518dd63a549f672cc75b9f4057713abfe3f62d0ca190d080ad402d14',
            '1cd5d022154c46503c1ed7de97e0e0a0bfe3cd4486f7347fb551cf1ca540c67b',
        ),
    },
    1264: {
        'name': 'glimmora', 'stone': 781, 'geometry': ('88020000', '880b0000'),
        'shifts': (-1, 1),
        'source': (
            '7203300328a56575259de9540384777bf2e0eae73dfaf8ef94de0f29cd4ee786',
            '93d71450f9bade09a1311a7fe98fe6cbd85e54e4e3027bae2bf5184b122cd378',
            '02a78bd35f7f00a369caa101586872f8fa8466b9e7b864df7580502a115cccf8',
            'adc7f3da05e0a4658b147d54bab475e5e0be63a8fa97498d03f79e4a3180ea6c',
        ),
        'decoded': (
            '94d4a09d3353df1074e51109cad9f57a8cc86eb8c98b4a0f13ef2bd393995483',
            '7c4283de9f10cdb72dc4beb6279d7425ef072dad38cf1a8cc9b4e725a4d8473f',
            'd03f2e5d5d693dfcab73c7e386b0c4178f113552e49eef5031a6da133eca7daa',
            '7974217de11edd2882d21c52107da20cf79979537d4c4a61118364a4e5080147',
        ),
    },
}
MAGIC = b'MEGAPIC2'
DIRECTORY = struct.Struct('<8s4I')
DESCRIPTION_KEYS = {'baxcalibur_text': 'mega_baxcalibur_rows',
                    'raichu_x_text': 'mega_raichu_rows',
                    'raichu_y_text': 'mega_raichu_rows',
                    **{f"{profile['name']}_text": f"mega_{profile['name']}_rows"
                       for species, profile in PROFILES.items() if species != mega.SPECIES}}

# RH-Hideout fan sprites from the pinned extra battle art manifest, with final stone descriptions.
NEXT86_PROFILES = {
    538: {
        'name': 'heatran', 'stone': 769, 'geometry': ('880a0000', '880e0000'),
        'shifts': (0, 0),
        'source': (
            '8e368fd563c607bbfd890034b3f9254a3ef1851b56ca1faa1b49e8e59c506d5f',
            'd306526730250731a9fe458e300b46bd7338b461b11a6dd9189cfb752a889040',
            '4f3953dcc9dcc87faabc8b039fad399d9a5a333c55de9c39e5c0ff43ed684f1f',
            'c6867c20bb632f8117d7678d15faff20618104adbc6e0b02a0ef03fe5fae4cd0',
        ),
        'decoded': (
            '97070ca8303bb37fec62ad425a7631fdd8e4fcb475505a41ff6b199214d676d4',
            'c700bd9f0f2a095ff2593b53703693a0baed57fcbc58dc270568035eacc84e63',
            '328e05b14a042112ed9171d4f505fd76f122a57f2836afca41bede808aa67f72',
            '311cd8a821c9f28232cdfdfc5f397084353de1c753728a8a20266e4f9379d417',
        ),
    },
    544: {
        'name': 'darkrai', 'stone': 770, 'geometry': ('88060000', '88000000'),
        'shifts': (0, 0),
        'source': (
            '8d0c6b02938e62d06091caf861c287412f09b7dd1e85e07d82c1dab6381ba29d',
            '53b51145c4b427d5bda32af199d224fc40e5804fb6d83f91b48d2f54577ee31b',
            '0bfb2d6e53b2d21647cdff37bea929fd1638fbd2c6070e69259d8a2546cdf5a3',
            '2d2b2a498d6b06a4e422cb20b960dd7754880264e510695bcb1c1301513e0c1d',
        ),
        'decoded': (
            'd56901a28ea14b510313ca640bfe79e129e96d577233d8259263bab245145364',
            'edd75ec8aa6cec2289f4b5f47164854495bb9651c9f70424dba45f0fb5105e45',
            '07a734b63f58daaa6cfa60d04d8cbae3928e8735191f7cddb8d9c7149a8abaa7',
            'af97e20c86d082569494efb952b408fcaddfa5f62f10db5b365393daeaff1459',
        ),
    },
    854: {
        'name': 'magearna', 'stone': 245, 'geometry': ('45010000', '64050000'),
        'shifts': (0, 0),
        'source': (
            '7936f663163131d220b4a7476ca0b53a79d57f42a0c659a6c148409b45507ec7',
            '26a85fc60a18e158c089e36119ba21d574a71adc119588844fcbd91d39d277c7',
            'a63c51f066940d483ce839e77348f9e1565fc0cd1f8748057a5b82819dfd9e74',
            'b3feb5716f7dddc2c113d63ad221279fafdbd3fcdb58b5e927863ec9aadeba16',
        ),
        'decoded': (
            '5021dbcfe3741fdc2ef9078d806b8fab04800688e46a3ade0031047e3feaa771',
            '9c4e7327fe974edb99a52964c7599d5efa086612a740557616db51b4a76b4232',
            'cf19f03c32caaf4611a299541677a9476b557336c3d16982a3b8aaaeb0c0f1bf',
            '1c0f2092193cd7f8619a63796fb91fbb9b36033a2871e0b344c4d7134001ab4e',
        ),
    },
    967: {
        'name': 'zygarde', 'stone': 771, 'geometry': ('45000000', '64000000'),
        'shifts': (0, 0),
        'source': (
            '80b072e7631b1c2a74dc73cfae61856fc4053ccbf535b59dab4e552849261737',
            'be97157035580a142314303ae58f1e76186051a55e5d6747aec6f7025d0115ab',
            'ae8ce3da198056eedf30738efb32a72caa521c40bc37feb9b4e6d58a07360c51',
            'd44e93f69b5d2d75ba3454a80554680fc77cffe5aea37bb86126b39915c9d76c',
        ),
        'decoded': (
            'edb198616e190f64988c2ffcd0692acd05c717967e7af4257ad9f4f4833881d5',
            '3e7f2d33da68bdcd7ecd16cbe36fc786ea8c47d35f3c409f3523eb30f2ae99e1',
            '5507fa26a72c201cad376d7507ccc30347ce95f6954433f43893370ff7a06db3',
            '891e83dd2c847f2b166afca154cb0bb28e8a652444f59c42f80c8f38199819b0',
        ),
    },
    1075: {
        'name': 'zeraora', 'stone': 246, 'geometry': ('45020000', '64060000'),
        'shifts': (0, 0),
        'source': (
            'a82940888fba6c366341edec22eda366d3a91491330777fc6a7035fe9d1220e7',
            '8b2814064a068a04d089f1618ec70b8b89136aae1907c77f548a9881bff2bb8b',
            'f135d23cd35daf1faef0f303de26fd1e512aed0e6228754e14a74fc594a8f0fe',
            '585c1cc13cd4ab014208f71b8e6503022753d469e2718ddc9d2256235742fa2d',
        ),
        'decoded': (
            '2610a68c7a6869d96148b88940a2301069a6487741aff2a22a5b8d6e77a1c7ea',
            '3d695dec0d94ef41d46f7941c3958dc2878b4533d8a6c81135a382aca173cedd',
            '03c8dd6dad850844ebcb0c7ff3c986b70fe426d9c3a06c79fcbe7e82f33e5d84',
            '9c2bdb5d1444bab5eea6f3b207af3dd3acd3d56d638a3f2dcbbf8bc31e114f8d',
        ),
    },
}
PROFILES.update(NEXT86_PROFILES)


@lru_cache(maxsize=None)
def description_payload(original):
    for form in ('X', 'Y'):
        if original == encode_text(f'让雷丘在战斗中超级进化为{form}形态，沿用原有外观。'):
            return encode_text(f'让雷丘在战斗中{{换行}}超级进化为{{换行}}{form}形态。', len(original))
    suffix = encode_text('在战斗中超级进化，沿用原有外观。')
    if not original.endswith(suffix):
        raise RomError('Mega stone description lacks its exact legacy appearance text')
    return original[:-len(suffix)] + encode_text('{换行}在战斗中{换行}超级进化。', len(suffix))


def update_stone_descriptions(project):
    rom = project.rom
    art_rows = art._owner(rom)
    native = mega._owner(rom)
    original = mega.programs(native)
    updated = []
    with rom.transaction('Correct stone descriptions for installed Mega artwork'):
        for key, art_key in DESCRIPTION_KEYS.items():
            if art_key in art_rows:
                offset = native[key] - GBA_BASE
                replacement = description_payload(original[key])
                if rom.read(offset, len(replacement)) != replacement:
                    rom.write(offset, replacement)
                    updated.append(key)
        mega._owner(rom)
    return updated


def assets(species):
    profile = PROFILES[species]
    root = gen9_assets.ROOT / 'references/ue56-extra-battle-art/graphics/pokemon'
    root /= f"{profile['name']}/mega"
    return _load_assets(root, profile)


def _load_assets(root, profile):
    blocks = tuple((root / file).read_bytes() for file in FILES)
    if tuple(sha256(blob).hexdigest() for blob in blocks) != profile['source']:
        raise RomError('Pinned Mega art source differs')
    pictures = []
    for blob, shift in zip(blocks[:2], profile['shifts'], strict=True):
        pixels, _ = decode_indexed_png(blob)
        if len(pixels) != 64 or any(len(row) != 64 for row in pixels):
            raise RomError('Pinned Mega picture must be 64 by 64 pixels')
        pictures.append(saved.move_picture(encode_4bpp_tiles(pixels), shift))
    palettes = tuple(gen9_assets._palette(blob).ljust(32, b'\0') for blob in blocks[2:])
    result = (*pictures, *palettes)
    if tuple(sha256(raw).hexdigest() for raw in result) != profile['decoded']:
        raise RomError('Decoded Mega art differs from the pinned asset')
    return result


def _party(rom, species, profiles=mega._owner):
    profile = PROFILES[species]
    addresses = profiles(rom)
    if species != mega.SPECIES and profile['name'] + '_text' not in addresses:
        raise RomError('Mega art requires its exact native battle profile and geometry')
    geometry = [(species, profile['geometry'])]
    if 'alias' in profile:
        geometry.append((profile['alias'], profile['alias_geometry']))
    for member, expected in geometry:
        actual = tuple(rom.read(rom.pointer(reference) + 4 * member, 4) for reference in (0x2DC78, 0xA5E8C))
        if actual != tuple(bytes.fromhex(value) for value in expected):
            raise RomError('Mega art requires its exact native battle profile and geometry')
    return addresses['party']


def _program(species, fallback, rows, party):
    code = selector_code(species, fallback, rows, party, alias=PROFILES[species].get('alias'))
    return code + DIRECTORY.pack(MAGIC, species, fallback, rows, party)


def owner(rom, selector, *, species, profiles=mega._owner):
    allocations = dict(rom.allocations)
    start = selector - GBA_BASE
    end = allocations.get(start)
    if start & 3 or end is None or end - start <= DIRECTORY.size:
        return None
    marker, recorded_species, fallback, rows, party = DIRECTORY.unpack(rom.read(end - DIRECTORY.size, DIRECTORY.size))
    if marker != MAGIC or recorded_species != species:
        return None
    if _party(rom, species, profiles) != party or rom.read(start, end - start) != _program(species, fallback, rows, party):
        raise RomError('Mega art requires its exact native party selector')
    decoded = art._paired_art(rom, allocations, rows)
    if tuple(sha256(raw).hexdigest() for raw in decoded) != PROFILES[species]['decoded']:
        raise RomError('Installed Mega art differs from the pinned asset')
    return fallback, rows


def pointer_slots(rom):
    """Return only pointer words in the verified alternate Mega sprite tables."""
    owners = art._owner(rom)
    slots = set()
    keys = [f"mega_{profile['name']}_rows" for profile in PROFILES.values()]
    starts = [owners[key] - GBA_BASE for key in keys if key in owners]
    if 'mega_raichu_rows' in owners:
        start = owners['mega_raichu_rows'] - GBA_BASE
        starts.extend((start, start + 2 * art.ROW.size))
    for at in starts:
        slots.update(range(at, at + 2 * art.ROW.size, 4))
        front, back, _, _ = art.ROW.unpack(rom.read(at, art.ROW.size))
        for stream in (front, back):
            at = stream - GBA_BASE
            slots.update(range(at, at + art.STREAM.size, 4))
    return slots


def install(project, species=613, *, tile_runs=None):
    profile = PROFILES[species]
    rom = project.rom
    owned = art._owner(rom)
    key = f"mega_{profile['name']}_rows"
    if key in owned:
        raise RomError('Mega art is already installed')
    previous = summary._programs(rom)
    summary._owner(rom)
    fallback = art.selector(rom, owned)
    party = _party(rom, species)
    pictures = assets(species)
    reuse = saved._resident(project, owned, species, pictures)
    if tile_runs is not None:
        needed = {*art.picture_parts(pictures[0], tile_runs[0]),
                  *art.picture_parts(pictures[1], tile_runs[1]), *pictures[2:]}
        reuse = {raw: pointer for raw, pointer in reuse.items() if raw in needed}
    with rom.transaction(f"Show Mega {profile['name'].title()} in the native battle renderer"):
        placed = art.place_paired_art(project, (pictures,), len(_program(species, fallback, GBA_BASE, party)),
                                      use_fragments=True, reuse_streams=reuse, tile_runs=tile_runs)
        rows, selector = placed['rows'], placed['selector']
        rom.write(selector - GBA_BASE, _program(species, fallback, rows, party))
        rom.write(owned[art.SEED] - GBA_BASE, art._seed(selector))
        if art._owner(rom).get(key) != rows:
            raise RomError('Mega art did not reach the native battle renderer')
        summary.upgrade_forms(project, previous=previous)
    return placed
