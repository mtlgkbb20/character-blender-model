---
name: blender-model
description: character-turnaround plugin'inin ürettiği karakter profillerinden (ön, yan, arka, arka profil, üst görseller, spec.json, brief.md, character.js) karakterin 3D modelini Blender'da kurar ve .blend, .glb, .fbx, .obj olarak dışa aktarır; istenirse basit bir iskelet (rig) ekler. Kullanıcı bir turnaround'dan / karakter profillerinden / model sheet'ten Blender modeli, 3D model, GLB/FBX ya da oyun motoru için karakter istediğinde kullan.
argument-hint: "[karakter klasörü veya adı] [istekler]"
allowed-tools: Read, Write, Bash, Glob, AskUserQuestion, Agent
---

# Profillerden Blender modeli

Kullanıcının isteği: **$ARGUMENTS**

Amaç: character-turnaround çıktısındaki profillere sadık bir 3D karakter modelini
**Blender'da** kurmak. Model, Blender'ın Python API'si (bpy) ile prosedürel olarak
yazılır, Blender başsız (`--background`) çalıştırılır, aynı beş açıdan render alınıp
referans görsellerle yan yana karşılaştırılır. Ücretli hiçbir servis kullanılmaz;
gereken tek şey kullanıcının bilgisayarındaki Blender'dır.

Kullanıcıyla **kullanıcının yazdığı dilde** konuş (Türkçe yazdıysa Türkçe).

## 1. Blender'ı kontrol et

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/run_blender.py" --check
```

Bulunamazsa (exit 2) kullanıcıya kısaca söyle: Blender'ı https://www.blender.org/download/
adresinden ücretsiz kurabilir (4.2 veya üstü), farklı bir yerdeyse `BLENDER_PATH`
ortam değişkenine blender çalıştırılabilir dosyasının yolunu verebilir. Kurulana
kadar devam etme.

## 2. Karakter klasörünü bul

Sırayla:

1. `$ARGUMENTS` bir klasör yoluysa onu kullan.
2. Değilse `turnarounds/*/spec.json` dosyalarını ara (Glob). `$ARGUMENTS` bir ad içeriyorsa
   ona uyanı seç; tek klasör varsa onu al; birden fazlaysa `AskUserQuestion` ile hangisi olduğunu sor.
3. Hiç yoksa kullanıcıdan profil görsellerini (ön, yan, arka; varsa arka profil ve üst)
   ve karakterin adını iste. Görselleri `turnarounds/<slug>/renders/<slug>_front.png`,
   `_side.png` (karakterin sol profili), `_back.png`, `_rear34.png`, `_top.png` adlarıyla
   kopyala. Görsellere `Read` ile bakıp `spec.json`'u kendin yaz (aşağıdaki alanlar).
   Önce character-turnaround plugin'ini çalıştırmayı da önerebilirsin.

Klasörde beklenenler (character-turnaround çıktısı):

| Dosya | Ne işe yarar |
|---|---|
| `spec.json` | ad, slug, boy (`height_m`), kafa sayısı (`head_heights`), palet (hex), render stili |
| `brief.md` | tüm açılarda sabit tasarım kuralları; birincil tarif |
| `character.js` | three.js modeli: ölçüler ve parçalar birebir buradan Blender'a aktarılır |
| `renders/<slug>_{front,side,back,rear34,top}.png` | referans profiller; Blender'a referans görsel olarak yüklenir ve karşılaştırmada kullanılır |

`spec.json` en az şunları içermeli: `name`, `slug`, `height_m`, `head_heights`,
`palette` (hex renkler). Eksikse görsellere bakıp tamamla.

## 3. Kısa sorular (en fazla 1 tur)

`AskUserQuestion` ile, isteğinden çıkarılamayanları sor (en fazla 3 soru):

- **Kullanım amacı**: "Oyun motoru (Unity/Unreal/Godot)" / "Blender'da düzenleyip render" /
  "3D baskı" / "Sadece görmek istiyorum". Oyun → rig önerilir ve GLB/FBX öne çıkar;
  3D baskı → kapalı (watertight) parçalar, ince parçalar kalınlaştırılır, rig yok.
- **İskelet (rig)**: "Evet, basit humanoid rig ekle" / "Hayır, sadece model".
- **Detay**: "Profillere birebir sadık (aynı stilize blockout)" / "Biraz daha detaylı ve
  yumuşak (subdivision, ek detaylar)".

Kullanıcı "sen seç" derse: amaç oyun motoru, rig evet, detay birebir.

## 4. Alt ajana devret

`Agent` aracıyla `blender-modeler` alt ajanını çağır (plugin içindeki adı
`character-blender-model:blender-modeler`). Görev metnine yaz:

- karakter klasörünün **mutlak yolu**,
- cevaplar: amaç, rig (evet/hayır), detay seviyesi,
- kullanıcının özel istekleri (ör. "kılıcı ayrı obje yap", "pelerini kalınlaştır").

## 5. Sonucu bildir

Alt ajan bitince `<klasör>/blender/renders/<slug>_compare.png` dosyasını `Read` ile
kendin de aç (üst satır: referans profiller, alt satır: Blender modeli, aynı açı ve
aynı ölçek). Bariz bir fark (eksik parça, yanlış renk, yanlış tarafta eşya, yüzen
parça) görürsen alt ajanı aynı klasörle, düzeltme notu vererek bir kez daha çağır.

Kullanıcıya ver:

- `blender/<slug>.blend`: Blender'da aç; referans görseller ön (Numpad 1), sağ (Numpad 3),
  arka (Ctrl+Numpad 1) ve üst (Numpad 7) görünümlerde modelin arkasında görünür,
  beş açının kamerası da sahnededir.
- `blender/<slug>.glb` (oyun motorları, web), `.fbx` (Unity/Unreal), `.obj` (+`.mtl`)
- `blender/renders/<slug>_compare.png` ve açı başına render'lar,
- alt ajanın bildirdiği parça sayısı, ölçüler ve bilinen sınırlar.

Değişiklik isterse (ör. "saçı uzat", "rig ekle") alt ajanı aynı klasörle tekrar çağır:
mevcut `model.py` düzenlenir, sıfırdan yazılmaz.
