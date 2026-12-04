# Character Blender Model (Claude Code plugin)

[character-turnaround](https://github.com/mtlgkbb20/character-turnaround) plugin'inin ürettiği
karakter profillerinden (ön, yan, arka, arka profil, üst) karakterin **3D modelini Blender'da**
kurar ve dışa aktarır:

- `.blend`: her parça ayrı, adlandırılmış obje; profiller referans görsel olarak sahnede, beş açının kamerası hazır
- `.glb` (Godot, web, Unity/Unreal eklentileriyle), `.fbx` (Unity/Unreal), `.obj` + `.mtl`
- İsteğe bağlı **rig**: 18 kemikli basit humanoid iskelet, parçalar kemiklere bağlı (poz verilebilir, animasyon yapılabilir)
- Aynı beş açıdan render ve **referansla karşılaştırma sayfası** (üst satır profil, alt satır Blender)
- **10 saniyelik tanıtım videosu** (`.mp4`): karttan çağırma, bekleme, saldırı ve yok olma efektleri

Tamamen ücretsiz: API anahtarı ya da ücretli servis yok. Model, Blender'ın Python API'si (bpy) ile
prosedürel olarak yazılır ve Blender başsız çalıştırılır.

![Ember Knight: üst satır turnaround profilleri, alt satır Blender modeli](examples/ember-knight/blender/renders/ember-knight_compare.png)

![Frost Witch](examples/frost-witch/blender/renders/frost-witch_compare.png)

## Kurulum

**Gereken:** [Blender](https://www.blender.org/download/) 4.2 veya üstü (ücretsiz) ve Python 3.

Blender standart yerine kuruluysa (Windows `C:\Program Files\Blender Foundation\…`, macOS
`/Applications/Blender.app`, Linux PATH/snap/flatpak/Steam) kendiliğinden bulunur. Başka bir
yerdeyse `BLENDER_PATH` ortam değişkenine blender çalıştırılabilir dosyasının yolunu ver.
Kontrol: `python3 scripts/run_blender.py --check`

Plugin'i ekle (bu repo hem plugin hem tek plugin'lik bir marketplace):

```text
/plugin marketplace add mtlgkbb20/character-blender-model
/plugin install character-blender-model@character-blender-model-marketplace
```

Kurmadan denemek için: `claude --plugin-dir /yol/character-blender-model`

İki plugin birlikte en iyi çalışır: önce character-turnaround ile profilleri üret, sonra bununla modelle.

## Kullanım

```text
/character-blender-model:blender-model turnarounds/ember-knight
```

ya da sadece "bu karakterin Blender modelini yap" demen yeterli.

1. **Blender kontrolü**: bulunamazsa kurulum notu verir.
2. **Klasör**: `turnarounds/<slug>/` (spec.json, brief.md, character.js, renders/). Sadece görselin varsa onları da kabul eder.
3. **Sorular** (tek tur): kullanım amacı (oyun motoru / Blender'da düzenleme / 3D baskı), rig olsun mu, detay seviyesi.
4. **Modelleme**: `blender-modeler` alt ajanı `model.py`'yi yazar (character.js varsa ölçüleri birebir aktarır), Blender'ı başsız çalıştırır, karşılaştırma sayfasına kendisi bakıp en fazla 4 tur düzeltir.
5. **Çıktılar**: `turnarounds/<slug>/blender/`
   - `<slug>.blend`, `<slug>.glb`, `<slug>.fbx`, `<slug>.obj` + `.mtl`
   - `renders/<slug>_compare.png` ve açı başına render'lar

`.blend` dosyasını açınca: Numpad 1 (ön), Numpad 3 (sağ/yan), Ctrl+Numpad 1 (arka) ve Numpad 7 (üst)
görünümlerinde profil görselleri modelin arkasında yarı saydam durur; modeli elle düzenlemeye devam edebilirsin.

## Tanıtım videosu

Model kurulduktan sonra skill her seferinde 10 saniyelik bir video da üretir
(`blender/<slug>_showcase.mp4`, 960x540, 24 fps):

| Saniye | Bölüm |
|---|---|
| 0.0 - 2.8 | Karttan çağırma: kart büyü çemberinden yükselir, ışık sütunu, karakter sütundan çıkar |
| 2.8 - 4.5 | Bekleme: nefes alma, etrafa bakma |
| 4.5 - 7.0 | Saldırı: hazırlık, atılma, enerji kesiği, darbe dalgası, kamera sarsıntısı |
| 7.0 - 10.0 | Yok olma: darbe, sendeleme, çöküş, parçaların kıvılcımlarla dağılması |

Elle: `python3 scripts/run_blender.py --showcase --dir turnarounds/ember-knight`
(`--engine eevee` GPU'da hızlı, `--color "#hex"` efekt rengi, `--frames 30,90,136` sadece önizleme kareleri,
`--width/--height/--samples` kalite). Kart tasarımı plugin'e özgüdür; karakterin ön profili ve adı kartın üzerindedir.
Kol ve bacak hareketleri için modelin `--rig` ile kurulmuş olması gerekir.

## Elle kullanım

Klasörde `spec.json` ve `model.py` varken:

```bash
python3 scripts/run_blender.py --dir turnarounds/ember-knight --rig
```

| Seçenek | Anlamı |
|---|---|
| `--rig` | humanoid iskelet ekle ve parçaları bağla |
| `--no-render` / `--no-export` | render ya da dışa aktarma adımını atla |
| `--engine cycles\|eevee\|workbench` | render motoru (varsayılan Cycles CPU: her makinede çalışır) |
| `--samples 24`, `--size 640` | render kalitesi ve yüksekliği (px) |
| `--outline 0` | render'daki çizgi film dış çizgisini kapat |

`model.py`'nin yazımı ve yardımcıların listesi: [agents/blender-modeler.md](agents/blender-modeler.md).
Yardımcılar, turnaround plugin'indeki three.js `H` nesnesiyle aynı adları ve aynı koordinat
sistemini kullanır (Y yukarı, karakter +Z'ye bakar, solu +X); bu yüzden bir `character.js`
neredeyse satır satır çevrilir ve Blender modeli profillerle birebir örtüşür.

## Yapı

```text
.claude-plugin/plugin.json         plugin bilgisi
.claude-plugin/marketplace.json    tek plugin'lik marketplace
skills/blender-model/SKILL.md      klasörü bulma + sorular + devretme
agents/blender-modeler.md          bpy modelleme, çalıştırma, karşılaştırma alt ajanı
scripts/run_blender.py             Blender'ı bulur ve başsız çalıştırır (sadece stdlib)
scripts/blender_build.py           Blender içinde: model.py'yi kurar, referans/kamera, export, render, karşılaştırma
scripts/bhelpers.py                modelleme yardımcıları (H)
scripts/rig.py                     humanoid armature ve parça-kemik bağlama
scripts/blender_showcase.py        10 sn video: karttan çağırma, bekleme, saldırı, yok olma
examples/ember-knight/             örnek: spec.json, model.py, referans profiller, Blender çıktıları
examples/frost-witch/              örnek (chibi)
```

## Sınırlar

- Modeller ilkel parçalardan (küre, kapsül, döndürülmüş profil, ekstrüzyon, boru) kurulan stilize
  modellerdir: kart oyunu / oyun prototipi / blockout kalitesi. Heykel (sculpt) detayı ya da fotogerçekçi yüzey yok.
- Dokular (texture) ve UV açılımı yok; renkler malzeme renkleridir. Texture boyamak istersen Blender'da UV açman gerekir.
- Rig "rigid" bağlamadır: her parça tek bir kemiği izler. Kol ve bacak gibi ayrı parçalardan kurulduğu
  için poz vermeye yeter; tek parça örgü (organik deri) gibi yumuşak bükülmez.
- Render'lar Cycles CPU ile alınır; ışıklandırma yüzünden renkler turnaround'daki toon görünümünden biraz farklı tonda olabilir.
