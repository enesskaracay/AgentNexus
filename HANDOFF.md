# AgentNexus devralma kaydı

## Görev ve kapsam

AgentNexus’u Cursor’un başlattığı mimariye göre aşama aşama geliştir. Kullanıcı sonraki ajanın devralabileceği güncel bir Markdown kaydı istedi. Cursor tesliminden sonraki adım GitHub Copilot CLI ile sınırlı.

Cursor’un [mimari planı](<C:/Users/EXCALIBUR/.cursor/plans/agentnexus_architecture_8a979b4b.plan.md>) tasarım referansıdır. Buradaki kayıt, çalışma alanında doğrulanan ilerlemeyi gösterir.

## Son doğrulanan durum

### GitHub Copilot CLI devri

- [Copilot adaptörü](src/agentnexus/coding_tools/copilot.py) sürümü ve gerekli programatik seçenekleri yoklar. GitHub hesabıyla `copilot login` üzerinden OAuth girişi yapılabilir. CLI ayrıca `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN` ve belgelenen kayıtlı oturum seçeneklerini kullanabilir. AgentNexus doğrulanmış giriş durumunu CLI’ın stdio sunucusunda `auth.getStatus` ile okur. `0008_copilot_probes` migrasyonu yoklama metadatasını saklar. Ham hesap ve süreç çıktıları saklanmaz. Belgeler 14 Aralık 2026’da kontrol edildi. [Kimlik doğrulama](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli) · [Programatik CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-programmatic-reference)
- CLI, ayrı bir geçici dizinde `--prompt` ve NDJSON ile yalnızca yapılandırılmış bir adım değerlendirmesi üretir. `--available-tools=ask_user` araç kümesini sınırlar, `--no-ask-user` soru için durmayı kapatır. Dosya, komut, ağ ve bellek izinleri açıkça reddedilir. Özel talimatlar, yerleşik MCP sunucuları ve oturum eşitleme kapatılır. Komut çıktı akışındaki araç olayları ile Git değişikliği denetlenir. Dosya düzenlemelerini ve gerçek testleri AgentNexus’un mevcut iş akışı uygular. [Komut ve izin referansı](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference)
- CLI kimlikle `--resume` ve yeni sürümlerde tam kimlik için `--session-id` sunar. Yerel devam, önceki çalışma dizinini ve onayları taşıyabildiği için AgentNexus geçici değerlendirme oturumuna bunları aktarmıyor. Aynı görev ve Git çalışma ağacı taşınabilir checkpoint ile devam ediyor. Hazır olmayan veya kurtarılabilir Copilot çalışması mevcut `HANDOFF.md` ve kopyalanabilir devam metnini üretir. [Oturum geçmişi](https://docs.github.com/en/copilot/how-tos/copilot-cli/use-copilot-cli/chronicle) · [İzinler](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-cli)
- Giriş doğrulanınca stdio üzerindeki `account.getQuota` hesap kotası için yoklanır. Yalnızca sorgunun durumu kaydedilir. Etkileşimli `/usage` oturumun tüketimini gösterir. Çalışma sırasında kota kesintisi görevi devre hazır bırakır. [Hesap kotası ve oturum ölçümleri](https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/usage-and-billing)
- Gerçek `copilot.exe` 1.0.125, geçici Windows profilinden ve mevcut hesap ortamından `providers probe copilot` ile yoklandı. İki ortam da giriş yapılmadığını bildirdi. Gerçek CLI güvenli prompt seçeneklerini kabul etti ve model çağrısından önce kimlik doğrulama hatasıyla, sıfır premium istek bildirerek durdu. Canlı model sonucu ve hesap kotası açık.
- [Copilot testleri](tests/test_copilot.py) eksik CLI, kapalı oturum, eksik güvenli araç seçeneği, başarılı devir, kota kesintisi ve araç isteğini ayrı senaryolarda kapsar. Başarılı devirde gerçek pytest, izinli Git farkı, HEAD, indeks, staged, unstaged ve untracked değişiklikler denetlenir. Geçici Windows profilinde Copilot ve Cursor odak koşusu `12 passed in 16.78s`, genel regresyon `82 passed in 117.20s` sonucunu verdi. `git diff --check` temiz.

Windows’ta AgentNexus doğrudan yerel `copilot.exe` kullanır. Hedefte gerçek test komutu yapılandırıldıktan sonra `.agentnexus/providers.yaml` dosyasına profil ekle.

```yaml
providers:
  - id: copilot
    kind: copilot
```

```powershell
copilot login
.\.venv\Scripts\agentnexus.exe providers probe copilot --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe resume --provider copilot --workspace 'C:\hedef-repo'
```

Otomatik devam açılamadığında aynı depoda `agentnexus handoff --workspace 'C:\hedef-repo'` komutunun `prompt` alanını Copilot’a kopyala. Üretilen `HANDOFF.md` aynı metni içerir. Kullanıcıya ait kök devir dosyası varsa AgentNexus kendi çıktısını `.agentnexus/HANDOFF.md` altına yazar.

### Cursor devri

- 14 Aralık 2026’da resmi CLI yayını, Windows dağıtımı ve SDK referansları incelendi. Cursor Agent CLI tarayıcı girişiyle mevcut Cursor hesabını kullanabiliyor. CLI oturumu hazırsa ayrı API anahtarı gerekmez. Otomasyon için kullanıcı anahtarı `CURSOR_API_KEY` de kullanılabilir. `@cursor/sdk` yerel ve bulut model çağrılarında bir anahtar kullanır. SDK’nın tarayıcı girişi de anahtar oluşturur. Cursor sayfalarının bir bölümü güncel Grok Build belgelerine yönleniyor. Adaptör Cursor Agent komut sözleşmesini resmi Windows paketinin gerçek yardım çıktısıyla doğruluyor. [Cursor Agent CLI](https://cursor.com/blog/cli) · [Windows paketi](https://cursor.com/install?win32=true) · [TypeScript SDK](https://docs.grok.com/build/agents-window/sdk/typescript)
- Yerel SDK, `cwd` içindeki commit edilmemiş dosyaları okuyabilir. Cloud çalışma ortamı uzak repoyu bir ref üzerinden klonlar ve yereldeki dirty worktree’yi otomatik taşımaz. Deploy odaklı `@cursor/agent-sdk` da ayrı bir akış. AgentNexus yerel CLI ve mevcut çalışma ağacıyla devam eder. [Yerel ve bulut SDK karşılaştırması](https://github.com/cursor/plugins/blob/main/cursor-sdk/skills/cursor-sdk/references/runtime-choice.md) · [Agent SDK duyurusu](https://cursor.com/changelog/agent-sdk)
- [Cursor adaptörü](src/agentnexus/coding_tools/cursor.py), editör açıcıdan ayrı `cursor-agent` komutunu kullanır. Windows dağıtımındaki Node ve `index.js` girdisini kabuk ayrıştırması olmadan çağırır. `--version`, `--help` ve `status` sonuçları SQLite `cursor_probes` tablosuna yazılır. `status` komutu giriş yokken 0 döndürebilir. Bu durum açık mesajdan anlaşılır. API anahtarı ve ham hesap çıktısı kaydedilmez.
- Cursor Ask yalnızca bekleyen adımın yapılandırılmış değerlendirmesini (`StepResult`) üretir. Ask, repo dışında boş bir geçici dizinden ve taşınabilir checkpoint metadatasıyla çalışır. `--trust` yalnızca o geçici dizine uygulanır. **Kod değişikliklerini AgentNexus iş akışının Backend ve QA aşamaları**, tarifte atanmış yollarda `ToolGateway` üzerinden uygular. AgentNexus testleri ve Git farkını doğrular. Araç olayı veya Cursor sürecinde Git farkının değişmesi çalışmayı reddeder. Commit ve push işlemi yok.
- Kurulu editörün yanında sistem PATH’inde Cursor Agent bulunmadı. Resmi `2026.12.10-bbb5732` Windows paketi kurulum betiği çalıştırılmadan geçici dizinden denendi. Gerçek `providers probe cursor`, Ask, JSON akışı ve yerel çalışma alanı seçeneklerini buldu. Geçici ve mevcut profilde `status` giriş yapılmadığını bildirdi. Canlı model isteği açık.
- [Başarılı devir testi](tests/test_cursor.py), Ask dublöründen gelen değerlendirmeden sonra AgentNexus’un `taskflow/api.py` ve `tests/test_priority.py` üzerindeki değişikliklerini, gerçek pytest’i ve onayı kapsar. HEAD, indeks, staged, unstaged ve untracked dosyalar korunur. Canlı Cursor model çağrısı açık. Altı Cursor testi ayrıca eksik CLI, giriş yokken çıkış kodu 0, eksik Ask özelliği, izinsiz araç ve Windows başlatıcısını kapsar. Geçici Windows profilinde `6 passed in 8.75s`, genel regresyonda `76 passed in 105.41s` alındı.

Hedef `.agentnexus/providers.yaml` dosyasına Cursor profili ekle. Otomatik çalışma için hedefte gerçek test komutu yapılandırılmış olmalı.

```yaml
providers:
  - id: cursor
    kind: cursor
```

Windows için resmi Agent CLI kurulumu tamamlandıktan sonra yeni PowerShell oturumunda komutları çalıştır. `resume` komutuna çalıştırma kimliği verilmezse son checkpoint seçilir. [Resmi Windows kurulumu](https://cursor.com/install?win32=true)

```powershell
cursor-agent login
.\.venv\Scripts\agentnexus.exe providers probe cursor --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe resume --provider cursor --workspace 'C:\hedef-repo'
```

CLI kullanılamıyorsa `run --provider cursor` veya `resume --provider cursor` yerel devir paketini yayımlar. Aynı repoyu Cursor’da **yerel** olarak aç ve `agentnexus handoff --workspace 'C:\hedef-repo'` JSON çıktısındaki `prompt` alanını kopyala. Üretilen `HANDOFF.md` aynı metni içerir. Repo kökünde kullanıcıya ait bir devir dosyası varsa AgentNexus kendi çıktısını `.agentnexus/HANDOFF.md` altına yazar. Yerel Cursor görevi için kopyalanabilir ek talimat.

> Mevcut yerel çalışma ağacında devam et. Önce devir kaydındaki HEAD, hazır ve hazırlanmamış Git değişiklikleri, izlenmeyen dosyalar ve kalan adımları kontrol et. Bu devir için commit, push veya buluta taşıma yapma.

### Antigravity devri

- [Antigravity adaptörü](src/agentnexus/coding_tools/antigravity.py) `agy` sürümünü, yardım çıktısını, `login --status` ve kota sorgusunu yoklar. `0006_antigravity_probes` migrasyonu yalnızca güvenli yetenek ve durum metadatasını kaydeder. Resmi belgeler 14 Aralık 2026 tarihinde kontrol edildi. [CLI referansı](https://antigravity.google/docs/cli/reference/) · [Headless çalışma](https://antigravity.google/docs/cli/headless/) · [İzinler](https://antigravity.google/docs/permissions/?tab=cli) · [Kota sorgusu](https://antigravity.google/docs/cli/commands/usage/)
- Başlatma için NDJSON girdi ve çıktı kullanılır. CLI depo dışında çalışır. Dosya, komut, ağ ve MCP araçlarına geniş ret kuralları uygulanır. Araç olayı, başarılı çıkışa rağmen çalışmayı reddeder. Yapılandırılmış çıktı, gerçek test ve izinli Git farkı onaydan önce aranır. Aynı kapsamda kaydedilmiş tam konuşma kimliği varsa `--conversation` kullanılır. CLI bu seçeneği sunmuyorsa taşınabilir AgentNexus devri kullanılır.
- `agy usage --json` destekleniyorsa ve giriş açıksa sorgulanır. Yalnızca sorgunun durumu kaydedilir. Geçerli JSON tek başına seçili modelin kota durumuna karar verdirmez. Çalışma anında bildirilen kota kesintisi mevcut `handoff_required` akışına gider. Devam eden konuşmalarda birikimli token sayaçları yeniden sayılmaz.
- **Gerçek CLI:** Kurulu `agy.exe` 1.5.30 ile geçici Git deposunda `providers probe agy` çalıştı. Başlatma, şema, izin ve kimlikle devam seçenekleri ile `usage --json` yardımda görüldü. Hem geçici profilde hem mevcut oturumda `login --status` giriş yapılmadığını bildirdi. Hesap gerektiren kota sorgusu ve canlı görev açık.
- **Test dublörü:** [Antigravity testleri](tests/test_antigravity.py) eksik CLI, kapalı oturum, çıkış kodu 0 ile gelen kota hatası, manuel ve yerel devam, gerçek pytest, izinli Git farkı ve araç ihlalini kapsar. Geçici Windows profilinde odak koşusu `6 passed in 13.68s`, tüm regresyon `70 passed in 103.34s` sonucunu verdi. `git diff --check` temiz.

Bir hedefin `.agentnexus/providers.yaml` listesindeki örnek profil.

```yaml
providers:
  - id: agy
    kind: antigravity
```

```powershell
.\.venv\Scripts\agentnexus.exe providers probe agy --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe resume --provider agy --workspace 'C:\hedef-repo'
```

### Claude Code

**13 Aralık 2026 — Aşama 6’nın Claude Code kapsamı tamamlandı.** Başlangıçta `main`, `42bb4d9` commit’indeydi ve çalışma ağacı temizdi. Değişiklikler yerel çalışma ağacında. Geçici Windows kullanıcı dizininde birleşik regresyon `64 passed in 90.83s (0:01:30)` sonucunu verdi. Aşama 5’in 50 testi bu koşuya dahil.

### Claude Code demo doğrulaması

- [TaskFlow demo](examples/taskflow/run_demo.py) için `--claude` modu ve [Windows README talimatları](examples/taskflow/README.md) eklendi. Demo ayrı bir geçici Git deposunda yoklama, öncelik tarifi, şema, gerçek pytest, Git farkı, inceleme ve onayı yürütür. JSON raporu deneme, tekrar, süre ve CLI’ın bildirdiği token alanlarını içerir.
- Python 3.13 ile temiz, geçici Windows profiline yeni bir sanal ortam kuruldu. Onaylı bağımlılık indirmesinin ardından `pip install .[dev]` için yerel wheel deposu kullanıldı. AgentNexus wheel’i üretildi, kurulum ile `pip check` toplam 23,829 saniyede tamamlandı.
- Gerçek PATH üzerinde Claude CLI yokken `--claude` 2,545 saniyede `missing_cli` ile 1 döndürdü. SQLite’a yoklama yazıldı. Model çalışması ve tekrar sayısı 0, başarı oranı ve token alanları `null` oldu.
- Windows subprocess dublörüyle aynı komut `--runs 2` kullanılarak denendi. 2 çalışmanın 2’si onaylandı (%100). Toplam süre 19,381 saniye, `run` süreleri 4,204 ve 4,294 saniye. Bilerek geçersiz ilk şema ile 4 sağlayıcı denemesi ve 2 tekrar görüldü. Rapor 12 girdi, 8 çıktı olmak üzere 20 **sentetik** token gösterdi. SQLite onayı, gerçek pytest ve beklenen iki Git yolu doğrulandı.
- Canlı entegrasyon gerçek Claude CLI bulunmadığı için çalıştırılamadı. Canlı başarı oranı, süre, token kullanımı ve ücret için ölçüm yok. Varsayılan çevrimdışı TaskFlow örneği ayrıca `5 passed in 0.02s` sonucunu verdi.
- Aşama 5 ve 6’nın [devam](tests/test_handoff.py) ve [Claude](tests/test_claude.py) testleri, geçici Windows profilindeki temiz kurulumla `21 passed in 40.46s` sonucunu verdi. Aynı kurulumdaki genel regresyon `64 passed in 93.99s` sonucunu verdi. `git diff --check` temiz.
- 14 Aralık 2026 devam kontrolünde Windows PATH üzerinde `claude` hâlâ bulunamadı. Oturum açılmış gerçek CLI ile demo tek açık doğrulama.

## Aşama 6 değişiklikleri

- [Claude Code adaptörü](src/agentnexus/coding_tools/claude.py) `--version`, `--help` ve `auth status` çağrılarıyla CLI sürümünü, gerekli kısıtlamaları, yapılandırılmış çıktı, oturum devamı ve giriş durumunu yoklar. İzin verilen oturumlar uygulama tarafından üretilen UUID ve çalışma alanı, sağlayıcı profili, çalıştırılabilir dosya, Claude yapılandırma dizini kapsamına bağlanır. Gerekli iki oturum seçeneği eksikse CLI desteklediği sürece geçici oturum açılır. Windows’ta yerel `claude.exe` kullanılır.
- [Yoklama kaydı](src/agentnexus/memory/migrations/versions/0005_claude_probes.py), sürüm, UTC zaman damgası, 13 Aralık 2026 belge kontrol tarihi ve yetenek alanlarını SQLite `claude_probes` tablosuna yazar. Resmi belgelerde etkileşimli `/usage` bulunuyor. Headless kota sorgusu `unsupported` olarak kaydedilir. Çalışma sırasında reddedilen kota ve hız limiti olayları mevcut devir akışına girer. [CLI referansı](https://code.claude.com/docs/en/cli-reference) · [Headless kullanım](https://code.claude.com/docs/en/headless) · [Kullanım ve kota](https://code.claude.com/docs/en/costs) · [Akış olayları](https://code.claude.com/docs/en/agent-sdk/typescript)
- Claude depo dışında boş bir dizinden başlatılır. Sistem istemi sabittir. Depo talimatlarının otomatik yüklenmesi ve model araçları kapalıdır. Model girdisi yalnızca hedef, adım ve sınırlı checkpoint alanlarını içerir. Ham kimlik doğrulama ve süreç çıktıları saklanmaz. Model özetindeki bilinen anahtarlar saklamadan önce maskelenir. [Ortam değişkenleri](https://code.claude.com/docs/en/env-vars) · [Proje talimatları](https://code.claude.com/docs/en/memory)
- [Çalıştırma doğrulaması](src/agentnexus/application/run.py), Claude’un yapılandırılmış `StepResult` çıktısı ile AgentNexus’un gerçek test sonucunu ve Git kanıtını birlikte arar. Düzenlemeler iş akışında atanmış dosyalarda yapılır. HEAD ve indeks korunur. Testi geçen Git parmak izi onay anındakiyle eşleşir. Claude kullanılan çalışmalarda yapılandırılmış test komutu gerekir. Testin ham çıktısı saklanmaz. Devam aynı izinli yol sınırını korur.
- [Claude testleri](tests/test_claude.py) ayrı olarak eksik CLI, giriş yapılmamış hesap, biten kota, desteklenmeyen zorunlu özellik ve başarıyı doğruladı. Ek testler şema ve araç ihlalini, kapsam dışı değişiklikleri, başarısız gerçek testleri, izin sınırlarının devamda korunmasını, oturum devamını ve geçici oturumu kapsıyor. Gerçek Claude CLI PATH’te bulunamadı. Kurulu `agentnexus.exe` geçici Git deposunda gerçek `missing_cli` sonucunu ve SQLite kaydını doğruladı. Geri kalan Claude senaryoları `2.1.333` bildiren subprocess dublörüyle çalıştı. `pip check` ve `git diff --check` geçti.
- İlk Aşama 6 wheel denemesi mevcut sanal ortamda `setuptools.build_meta` bulunmadığı için durmuştu. Demo doğrulamasındaki temiz kurulumda wheel başarıyla üretildi ve kuruldu.

Hedef `.agentnexus/providers.yaml` dosyasında örnek profil.

```yaml
providers:
  - id: claude
    kind: claude
```

```powershell
.\.venv\Scripts\agentnexus.exe providers probe claude --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe run 'Geliştirme isteğini incele' --provider claude --workspace 'C:\hedef-repo'
```

## Aşama 5 değişiklikleri

- [Devam akışı](src/agentnexus/application/run.py) ve [checkpoint karşılaştırması](src/agentnexus/application/continuation.py), doğrulanmış model yanıtını ve tamamlanmış adımları aynı run içinde kullanıyor. Çalışma ağacı veya test komutu değişirse doğrulama yeniden çalışıyor. Mevcut Backend ve QA düzenlemeleri korunuyor.
- [Çalışma alanı kilidi](src/agentnexus/workspace/lease.py) aynı anda tek yürütücüyü kabul ediyor. `pause` etkin çalışmaya SQLite üzerinden istek bırakıyor ve yürütücü son kalıcı adım sınırında duruyor. `resume` bekleyen işlemleri sürdürüyor.
- [Sağlayıcı geçişi](src/agentnexus/interfaces/continuation.py) kota ve uygun hata sınıflarında yapılandırılmış profilleri sırayla yokluyor. `switch-provider` sıradaki model isteğinin seçimini kaydediyor. Token kullanımı tüm geçişlerde birikimli. Otomatik geçiş aynı komutun kalan süre bütçesini kullanıyor. Elle devam yeni bir süre penceresi açıyor.
- `handoff` mevcut hedef Git durumunu son checkpoint’le karşılaştırıyor. SQLite’a kaydedilen paket HEAD, değişen yollar, biten ve kalan işler, test kanıtı, düzenleme sınırları ve kopyalanabilir devam metni içeriyor. Hedefte kullanıcıya ait `HANDOFF.md` varsa çıktı `.agentnexus/HANDOFF.md` altına yazılıyor.
- [Codex adaptörü](src/agentnexus/coding_tools/codex.py) yeni CLI çalışmasında JSONL ve yapılandırılmış çıktı kullanıyor. Yalnız aynı profilin kayıtlı oturum kimliği varsa `exec resume` çağırıyor. Codex değerlendirmesi salt okunur. Dosya değişiklikleri AgentNexus’un görev yollarıyla sınırlandırdığı iş akışından yürütülüyor. Kurulu `0.177.4` CLI’ın yardım çıktısı gerekli seçenekleri doğruladı. Bu ortamda `login status` kullanıcı dizinini bulamadı ve canlı çağrı yerine subprocess dublörü kullanıldı. [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive)
- [SQLite 0004](src/agentnexus/memory/migrations/versions/0004_handoff.py) kontrol isteklerini ve paketleri kalıcı hale getiriyor, yeniden doğrulama sırasında önceki test çalıştırmalarını saklıyor. `review` Git değişiklik özetini ve kanıtı gösteriyor, `approve` güncel anlık görüntüyü `completed` olarak işaretliyor. `status` ve `history` çalıştırma kimliğini ve son durumu gösteriyor.

## Aşama 4 değişiklikleri

- [Sağlayıcı yapılandırması](src/agentnexus/providers/config.py) `.agentnexus/providers.yaml` profillerini yüklüyor. `run --provider` belirli bir sağlayıcı seçiyor. `providers list` bağlantı kurmadan profilleri gösteriyor. Varsayılan `fake` anahtarsız çalışıyor. Kimlik bilgileri seçilen profilin ortam değişkeninden okunuyor.
- [OpenAI uyumlu adaptör](src/agentnexus/providers/openai_compatible.py) `POST /chat/completions` kullanıyor. İstek yalnızca açık hedefi ve adım kimliğini taşıyor. `json_schema`, `json_object` ve `prompt` modlarında sonuç yerel `StepResult` şemasından geçiyor. Dosya işlemleri mevcut doğrulanmış iş akışı tariflerinden yürütülüyor.
- [Bütçe denetimi](src/agentnexus/harness/budget.py) kalan süreyi istek zaman aşımına ve kalan token bütçesini çıktı tavanına taşıyor. Geçersiz çıktı en fazla bir düzeltme isteği alıyor. Toplam bütçe, girdi dâhil sağlayıcının yanıtla bildirdiği kullanım üzerinden denetleniyor. Eksik kullanım defterde açıkça ayrılıyor.
- [Token defteri migrasyonu](src/agentnexus/memory/migrations/versions/0003_provider_usage.py) her model denemesini `provider_attempts`, bildirilen token’ları `token_ledger` tablosuna yazıyor. Gerçek model isteğinden hemen önce ve sonra checkpoint alınıyor. Geçerli sonuç, token kaydıyla aynı checkpoint’te saklanıyor.
- HTTP kimlik doğrulama, kota, hız limiti, yapılandırılmış çıktı ve ulaşım hataları ayrı sınıflandırılıyor. Kota ve hız limiti görevi `handoff_required` durumuna geçiriyor ve CLI 1 döndürüyor. `Retry-After` varsa kaydediliyor. Kullanıcı tarafından girilen geçersiz YAML değerleri hata mesajlarına eklenmiyor.

## Aşama 3 değişiklikleri

- [Ajan kaydı](src/agentnexus/agents/registry.py) hedef `.agentnexus/agents/*.yaml` manifestlerini yüklüyor. `agentnexus agents list` kimlikleri ve izinleri gösteriyor. Rol manifestleri yerleşik izin sınırlarını genişletemiyor. Reviewer’ın yazma ve komut çalıştırma yetkisi kapalı.
- [İş akışı planlayıcısı](src/agentnexus/orchestration/workflow.py), hedefi YAML `goals` listesinde eşleştiriyor veya `--workflow` ile seçilen tarifi yüklüyor. Görev kimlikleri, bağımlılıklar, ajan izinleri ve yazılabilir yollar doğrulanıyor. Demo planlama ve düzenlemeleri deterministik tariflerden geliyor. Eşleşmeyen hedefler Aşama 2 akışını kullanıyor.
- [Çalıştırma döngüsü](src/agentnexus/application/run.py), her rol adımının başlangıcını ve sonucunu aynı SQLite çalıştırmasında checkpoint’liyor. Mevcut `runs.data` JSON alanına plan, görev sahibi, durum ve rapor eklendi. Önceki kayıtlar yeni alanı boş okuyabiliyor. Hedef `HANDOFF.md` bu planı ve Reviewer raporunu gösteriyor.
- [TaskFlow örneği](examples/taskflow/README.md), `task-priority` ve `readme` tariflerini içeriyor. `Sadece README` hedefi, çekirdek koduna rol eklemeden tanımlanan Documentation ajanını kullanıyor. Backend, QA ve test çalıştırıcısı bu tarifte yer almıyor.

## Aşama 2 değişiklikleri

- [Yapılandırma](src/agentnexus/workspace/config.py), hedef `.agentnexus/config.toml` dosyasından test komutunu bir argüman dizisi olarak ve bütçe sınırlarını okur. Boş komutla Aşama 1’in çevrimdışı akışı çalışır. Var olan yapılandırma `init` tekrarında korunur.
- [Araç geçidi](src/agentnexus/harness/tools.py), izinleri dosyaya veya sürece erişmeden önce kontrol eder. Reviewer `read_text` ve `report` çağırabilir. Yazarlar yalnızca göreve verilen dosya yollarına yazabilir. Gerçek testleri ayrı harness profili, hedef deponun yapılandırdığı komutla çalıştırır.
- [Test çalıştırıcısı](src/agentnexus/harness/test_runner.py) hedef repo kökünde doğrudan süreç başlatır. Stdout, stderr, doğal çıkış kodu ve varsa zaman aşımı veya başlatma hatası kaydedilir. Başarısız testte `run_tests` kalan adım olarak saklanır ve CLI 1 döndürür.
- [Bütçe denetimi](src/agentnexus/harness/budget.py) varsayılan olarak iki sağlayıcı denemesi, 8.000 bildirilen token ve 120 saniye kullanır. Geçersiz yapılandırılmış model çıktısı için en fazla bir tekrar yapılır. Sahte sağlayıcı sıfır token bildirir.
- [Çalıştırma akışı](src/agentnexus/application/run.py), girişte ve testten hemen önce SQLite checkpoint’i yazar. Test tamamlandığında son checkpoint, araç çağrısı ve test sonucu birlikte güncellenir. [Alembic 0002](src/agentnexus/memory/migrations/versions/0002_harness.py) önceki kayıtları koruyarak checkpoint geçmişini ve test tablolarını ekler. `run` mevcut kurulumun şemasını otomatik yükseltir.
- [Markdown üretimi](src/agentnexus/memory/markdown.py), SQLite’taki son checkpoint’ten hedef `HANDOFF.md` dosyasını oluşturur. Hedef kökte elle yazılmış `HANDOFF.md` varsa çıktı `.agentnexus/HANDOFF.md` altına gider. Markdown, test çıktısından alıntı içerir. Tam metin SQLite’ta saklanır.

## Aşama 1 temeli

- [CLI](src/agentnexus/interfaces/cli.py) `init` ve `run` komutlarını sunuyor. `init`, hedef kökteki bağlam dosyalarını ve `.agentnexus` altındaki dört rol manifestini, sağlayıcı yapılandırmasını ve yerel `.gitignore` dosyasını yalnızca eksik olduklarında oluşturuyor.
- [Görev döngüsü](src/agentnexus/application/run.py), [domain portları](src/agentnexus/domain/ports.py) ve [sahte sağlayıcı](src/agentnexus/providers/fake.py) tek bir görevi API anahtarı olmadan işliyor. Başarısız sağlayıcı çıktısında kalan adım checkpoint’te tutuluyor. `completed` durumuna geçiş `waiting_for_approval` durumundan başlıyor. Kullanıcının `approve` komutu sonraki aşamada eklenecek.
- [Git çalışma alanı](src/agentnexus/workspace/git.py) HEAD’i, indeksi, değişen yolları ve dosya SHA-256 değerlerini kaydediyor. Aynı HEAD altındaki commit edilmemiş dosya değişiklikleri parmak izine yansıyor. SQLite ve yan dosyaları parmak izinden çıkarılıyor.
- [SQLite kayıt katmanı](src/agentnexus/memory/sqlite.py) ve [ilk Alembic migrasyonu](src/agentnexus/memory/migrations/versions/0001_kernel.py) görev, çalıştırma, durum geçişleri ve checkpoint’i tek işlemde saklıyor. Son yazım başarısız olursa bu işleme ait kayıtlar geri alınıyor.

## Çalıştırma ve doğrulama

Devam komutlarında `[RUN_ID]` verilmezse son checkpoint alınan çalışma seçilir. `pause` isteği, etkin çalışmayı bir sonraki checkpoint’te durdurur. `handoff` çıktısındaki `prompt` başka bir araca verilebilecek devam metnidir.

```powershell
.\.venv\Scripts\agentnexus.exe status --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe pause --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe handoff --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe switch-provider fake --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe resume --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe review --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe approve --workspace 'C:\hedef-repo'
```

Codex seçimini etkinleştirmek için hedef `.agentnexus/providers.yaml` içindeki `providers` listesine `id: codex` ve `kind: codex` olan bir profil ekle. `resume --provider codex` mevcut yerel CLI oturumunu ve izin desteğini yoklar. Manuel yol için `resume --provider manual` paketi yayımlar.

- Son regresyon koşusu `50 passed in 133.11s` sonucunu verdi. [Devralma testleri](tests/test_handoff.py) aktif duraklatma, önceki yanıtın kullanılması, dış düzenlemeyi koruma, kota geçişi, onay sonrası yeniden doğrulama ve Codex oturum kimliğini doğruladı. Anahtarsız TaskFlow demosu ayrıca `5 passed in 0.03s` verdi.
- Kurulu `agentnexus.exe` ile geçici Git deposunda manuel paket, sağlayıcı seçimi, aynı run kimliğiyle devam, inceleme, onay ve tekrar `resume` denendi. `0003` şemasından yükseltmede eski checkpoint ve test çıktısı doğrulandı. Wheel içinde Codex adaptörü ve `0004_handoff` migrasyonu yer alıyor. `git diff --check` ve `pip check` temiz.

Hedef `.agentnexus/providers.yaml` dosyası için örnek liste. Kullanacağın modelin kimliğini ve API temel adresini ayarla. OpenAI profili `OPENAI_API_KEY` ortam değişkenini okur. Yerel profil, kurulu bir Ollama modeli ve çalışan yerel uç bekler. [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) · [Ollama uyumluluğu](https://docs.ollama.com/api/openai-compatibility)

```yaml
providers:
  - id: fake
    kind: model
  - id: openai
    kind: openai_compatible
    base_url: https://api.openai.com/v1
    model: your-model-id
    api_key_env: OPENAI_API_KEY
  - id: ollama
    kind: openai_compatible
    base_url: http://127.0.0.1:11434/v1
    model: your-local-model-id
    response_format: json_object
    token_field: max_tokens
```

```powershell
.\.venv\Scripts\agentnexus.exe providers list --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe run 'Geliştirme isteğini incele' --provider openai --workspace 'C:\hedef-repo'
```

- Kurulu `agentnexus.exe` ile geçici Git deposunda yerel HTTP yanıtı, 10 token, SQLite kaydı ve hedef günlüğü doğrulandı. Test simgeleri sentetikti ve HTTP denemeleri yereldi.
- Son regresyon koşusu `43 passed in 118.70s` sonucunu verdi. [Sağlayıcı testleri](tests/test_provider.py), sıkı şema ve JSON modlarını, şema hatası sonrası tek düzeltmeyi, kota ve hız limiti ayrımını, eksik kullanım alanlarını, yansıtılan anahtarın gizlenmesini ve model yanıtından sonra kesintide özet ile token defterinin korunmasını doğruluyor.
- Aşama 4 sonrası anahtarsız TaskFlow demosu `5 passed in 0.04s` sonucunu verdi ve `waiting_for_approval` durumuna ulaştı.
- `git diff --check` ve `pip check` temiz. Wheel içinde sağlayıcı adaptörü, yapılandırma ve `0003_provider_usage` migrasyonu doğrulandı.

TaskFlow demosu kaynak örneği geçici bir Git deposuna kopyalıyor ve üretilen `HANDOFF.md` yolunu yazıyor.

```powershell
.\.venv\Scripts\python.exe -B examples\taskflow\run_demo.py
```

- Son demo `5 passed in 0.03s` sonucunu verdi. Çıktıda Backend, QA, harness ve Reviewer tamamlandı. Kurulu `agentnexus.exe agents list` üzerinden beş manifest de doğrulandı.
- Aşama 3 teslimindeki regresyon koşusu `29 passed in 79.75s` sonucunu verdi. [İş akışı testleri](tests/test_workflow.py), aynı tarifi tekrar uygulamayı, yeni ajan manifestini, başarısız bağımlılıkları ve Backend’den sonra kesinti olduğunda kalan işin SQLite ve hedef `HANDOFF.md` üzerinden okunabildiğini doğruluyor.

Proje içindeki `.venv` kullanıma hazır. `--workspace` hedef Git deposunu gösterir. `run` için geçerli bir HEAD gerekir. Gerçek pytest çalıştırmasını etkinleştirmek için `init` komutuyla üretilen `.agentnexus/config.toml` dosyasındaki `[tests]` bölümünün `command` satırını aşağıdaki gibi değiştir. Hedefin pytest kurulu Python yorumlayıcısını kullan.

```toml
[tests]
command = ["python", "-m", "pytest", "-q"]
```

```powershell
.\.venv\Scripts\agentnexus.exe init --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe run 'Geliştirme isteğini incele' --workspace 'C:\hedef-repo'
.\.venv\Scripts\python.exe -B -m pytest -q --tb=short
```

- Aşama 2 tesliminde [çekirdek testleri](tests/test_kernel.py) `20 passed in 30.53s` sonucunu verdi. Gerçek pytest başarı ve hata çıktısı, test çalışırken SQLite’ta görülen ön checkpoint, eski şemanın yükseltilmesi, Reviewer’ın yazma ve test engeli, deneme ve token limitleri, hatalı komut yapılandırması ve hedefte elle yazılmış handoff’un korunması doğrulandı.
- Kurulu `agentnexus.exe` ile yapılan gerçek süreç denemesinde 4 saniyelik bütçe, 20 saniye bekleyen test komutunu durdurdu. Kısmi stdout ve stderr, `failed` durumu ve kalan `run_tests` adımı SQLite ve hedef handoff’ta doğrulandı. Komutun tamamı Windows’ta 5,41 saniye sürdü.
- `git diff --check` ve `pip check` temiz. Geçici dizinde üretilen wheel içinde iki Alembic migrasyonu, test çalıştırıcısı ve Markdown modülü doğrulandı.

## Kararlar ve çözülen hatalar

- Windows’ta SQLite yan dosyaları eşzamanlı oluşup silinirken `Path.resolve()` zaman zaman yanlış yol hatası döndürdü. Denetim `lstat` ile bileşen bazında sembolik bağlantı ve junction kontrolüne taşındı. Düzeltme son stres denemesini geçti.
- SQLite + SQLAlchemy + Alembic ve Typer kullanılıyor. Paket Python `>=3.11` gerektiriyor. Doğrulama Python 3.13.5 ve Git 2.49 üzerinde yapıldı.

## Git durumu ve dikkat noktaları

- Proje klasörü `C:\Users\EXCALIBUR\Desktop\AgentNexus`. Aşama 5 başlangıcında `main`, `cc2fe0d` commit’indeydi. Aşama 6, Aşama 5’in değişikliklerini içeren `42bb4d9` üzerinden başladı. Uçtan uca doğrulamalar ayrı geçici Git depolarında yapıldı.
- Bu dosya AgentNexus geliştirme devrini taşır. Ürünün hedef Git deposunda oluşturduğu Markdown, o hedefteki son çalıştırmayı taşır.

## Sıradaki adım

- GitHub Copilot CLI oturumu açıldıktan sonra `providers probe copilot` ve test komutu yapılandırılmış bir geçici TaskFlow deposunda küçük bir devir çalıştır. Gerçek hesap kotası ile model çıktısını dublör sonuçlarından ayrı kaydet.
- Cursor Agent oturumu doğrulandığında test komutu ayarlanmış geçici TaskFlow deposunda küçük bir `resume --provider cursor` çalıştır ve gerçek Ask sonuç akışını doğrula.
- Oturum açılmış bir Antigravity hesabıyla `providers probe agy`, ardından test komutu ayarlanmış geçici TaskFlow deposunda küçük bir `run --provider agy` veya `resume --provider agy` çalıştır. Canlı izin, kota ve konuşma devamını dublör sonuçlarından ayrı kaydet.
- Claude Code için [canlı demo doğrulaması](examples/taskflow/README.md#with-claude-code-installed) açık. Kurulu ve oturum açılmış bir Claude CLI gerektiriyor.

## Güncelleme kuralı

Her doğrulanmış adımın ardından biten işi, ilgili dosyaları, çalıştırılan kontrolleri, açık hataları ve sıradaki somut adımı bu dosyaya yaz. Test sonucunu komut çıktısından aktar. Bu kayıt bir sonraki ajanın sohbet geçmişi olmadan devam edebilmesi için yeterli olmalı.
