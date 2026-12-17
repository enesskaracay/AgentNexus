# AgentNexus

AgentNexus, model değerlendirmelerini yerel Git çalışma alanına bağlı iş akışlarıyla yürütür. Checkpoint, sağlayıcı denemeleri ve test kanıtları aynı çalıştırmaya kaydedilir.

## Bu depoyu kodlama ajanınıza verin

Aşağıdaki mesajı Git ve terminal erişimi olan bir kodlama ajanına kopyalayın.

> AgentNexus’u kurup denememe yardım et. Bilgisayarımda yerel bir kopyası varsa onu kullan. Yoksa https://github.com/enesskaracay/AgentNexus adresindeki depoyu klonla ve `README.md` dosyasını oku. Bana önce API anahtarı gerektirmeyen TaskFlow demosunu mu denemek, yoksa kendi Git projemde bir görev mi başlatmak istediğimi sor. Kendi projemi seçersem proje klasörünü ve ilk görevimi sor. İşleme başlamadan önce hangi klasörde çalışacağını ve hangi komutları kullanacağını göster. İş bitince sonucu, geçen testleri ve varsa takıldığın adımı kısaca bildir.

TaskFlow demosu geçici bir Git deposunda çalışır. Canlı Codex → Antigravity devrini denemek için aşağıdaki Windows demo kılavuzunu kullanın.

[Yerel Web Kontrol Merkezi](#yerel-web-kontrol-merkezi) · [Manuel kurulum ve anahtarsız demolar](#windows-kurulumu-ve-anahtarsız-demolar) · [Canlı Windows devir demosu](#windows-demosu--canlı-codex--antigravity-devri)

## Yerel Web Kontrol Merkezi

Mevcut Python ortamında web bağımlılıklarını kurun. `--workspace` ile güvendiğiniz bir Git deposunu seçin. Daha önce başlatmadıysanız hedefte bir kez `init` çalıştırın. Hedef deponun bir başlangıç commit’i olmalı.

```powershell
python -m pip install -e '.[ui]'
agentnexus init --workspace '<hedef-repo>'
agentnexus ui --workspace '<hedef-repo>'
```

Terminalde gösterilen `http://127.0.0.1:8765` adresini tarayıcıda açın. `--port` ile farklı bir yerel port seçebilirsiniz. HTML, CSS ve JavaScript paketle birlikte gelir. Kontrol Merkezi her açılışta tek bir depo seçer ve o deponun CLI ile ortak SQLite geçmişini gösterir.

**New task** ile alttaki görev girişine geçin. Açıklamayı yazın, hedef depodaki bir workflow ve sağlayıcı seçin, ardından **Run** düğmesine basın. `fake` çevrimdışı örnek değerlendirme verir. Dosya düzenlemelerini workflow yapar ve testleri yerel test komutu çalıştırır. Orta alanda görev isteği, değerlendirme ve rol bazında adımlar görünür. **Context Handoff** iki ardışık sağlayıcı denemesinin profilleri farklı olduğunda gösterilir.

Sağ üstteki panel düğmesi kanıtları açar. **Changes** güncel Git değişikliklerini ve checkpoint’i, **Tests** kayıtlı komutu, çıktıyı ve çıkış kodunu gösterir. **Handoff → Create handoff** devir belgesini yayımlar ve kopyalanabilir devam istemini açar. **Approve**, görev onay bekliyor ve kanıt güncelse üç sekmenin altında da görünür. Dış düzenlemeden sonra **Changes** sekmesindeki yenile düğmesini, ardından **Revalidate** işlemini kullanın.

TaskFlow’u kendi deponuzdan ayrı bir kopyada deneyebilirsiniz. Geliştirme ve MCP testleri için `.[dev,mcp,ui]` bağımlılıklarını kurun, ardından AgentNexus kökünde şu komutları çalıştırın.

```powershell
$demo = Join-Path $env:TEMP ('agentnexus-ui-' + [guid]::NewGuid().ToString('N'))
python -B -c "import sys; from pathlib import Path; sys.path.insert(0, 'examples/taskflow'); from run_demo import prepare_demo; prepare_demo(Path(sys.argv[1]))" $demo
agentnexus ui --workspace $demo
```

Arayüzde `task-priority` ve `fake` seçin. Tamamlanan çalıştırmanın **Evidence** panelinde beş pytest testi ve güncel onay kanıtı görünür.

Demodan alınan [masaüstü görünümü](docs/screenshots/taskflow-completed.png), [test kanıtı](docs/screenshots/taskflow-tests.png) ve [mobil görünüm](docs/screenshots/taskflow-mobile.png).

Arayüzün tarayıcı regresyonlarını çalıştırmak için Node.js'in erişebildiği bir Playwright kurulumu ve Chromium gerekir. İsteğe bağlı `AGENTNEXUS_TEST_CHROMIUM` değişkeniyle kurulu Chrome'un yürütülebilir dosyasını seçebilirsiniz. `python -m pytest tests/test_web_browser.py -q` komutu her senaryo için ayrı bir TaskFlow kopyası hazırlar.

## Windows kurulumu ve anahtarsız demolar

PowerShell, Python 3.11 veya üstü ve Git gerekir. AgentNexus kaynak dizininde çalıştırın. Bu kurulum pytest’i ve yerel MCP demosu için gereken SDK’yı da yükler.

```powershell
py -3 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -e '.[dev,mcp]'
& $python -m pip check
```

**TaskFlow.** Bu komut geçici bir Git deposunda öncelik iş akışını çalıştırır. Beş pytest testi geçer ve görev `waiting_for_approval` durumuna ulaşır.

```powershell
& $python -B examples\taskflow\run_demo.py
```

**Elle görev devri.** Ayrı bir TaskFlow kopyası hazırlayın. `manual` ile başlatılan çalıştırma, `handoff_required` durumunu ve `HANDOFF.md` dosyasını bırakır. Bu komut için çıkış kodu `1` beklenir. `resume` ve `review` aynı hedefteki son çalıştırmayı kullanır. Devam sonunda aynı `run_id`, `approval_current: true` ve beş başarılı pytest testi görülür.

```powershell
$offlineDemo = Join-Path $env:TEMP ('agentnexus-offline-handoff-' + [guid]::NewGuid().ToString('N'))
& $python -B -c "import sys; from pathlib import Path; sys.path.insert(0, 'examples/taskflow'); from run_demo import prepare_demo; prepare_demo(Path(sys.argv[1]))" $offlineDemo
& $python -B -m agentnexus.interfaces.cli run 'Add task priority' --provider manual --workspace $offlineDemo
& $python -B -m agentnexus.interfaces.cli resume --provider fake --workspace $offlineDemo
& $python -B -m agentnexus.interfaces.cli review --workspace $offlineDemo
```

**Regresyon testleri.** Aşağıdaki komut sağlayıcı dublörleriyle otomatik geçişi ve yerel MCP testlerini de çalıştırır. Her koşu için yeni bir geçici dizin seçerek önceki pytest dizinlerinin izinlerinden bağımsız çalışır.

```powershell
$pytestTemp = Join-Path $env:TEMP ('agentnexus-pytest-' + [guid]::NewGuid().ToString('N'))
& $python -B -m pytest -q -p no:cacheprovider --basetemp $pytestTemp
```

## Windows demosu · Canlı Codex → Antigravity devri

TaskFlow’a öncelik alanı ekleyen demo, Backend tamamlanınca durur. İkinci komutla devri **elle tetiklersiniz**. Antigravity aynı AgentNexus çalıştırmasında yeni bir değerlendirme yapar ve AgentNexus kalan QA, pytest ve inceleme adımlarını yürütür.

**Ön koşullar.** Yukarıdaki kurulumu tamamlayın. `PATH` üzerinde yerel `codex.exe` ve `agy.exe` gerekir. Her iki CLI’da da oturum açık ve model kotası kullanılabilir olmalıdır. AgentNexus depo kökünde araçları kontrol edin.

```powershell
codex --version
codex login status
agy --version
agy login --status
```

**1. Codex ile başlatın.** Verilen dizin yeni olmalıdır. Demo orada bir TaskFlow kopyası ve yerel Git başlangıç commit’i oluşturur. **25.000 token yalnızca bu kopyanın demo bütçesidir.** AgentNexus’un 8.000 token varsayılanı ve çağrı öncesi bütçe kontrolü korunur.

```powershell
$demo = Join-Path $env:TEMP ('agentnexus-handoff-' + [guid]::NewGuid().ToString('N'))
& $python -B examples\taskflow\run_handoff_demo.py start $demo
```

`status` değeri `paused`, tamamlanan adım `implement-priority` olmalıdır. Çıktı, sonraki komutta korunacak `run_id` ve Backend `checkpoint_id` değerlerini gösterir.

**2. Antigravity’ye geçin ve inceleyin.** Aynı `$demo` dizinini kullanın. [Demo çalıştırıcısı](examples/taskflow/run_handoff_demo.py) kayıtlı Codex değerlendirmesini yeniden kullanmadan AgentNexus’un devam API’sinden yeni bir Antigravity değerlendirmesi ister.

```powershell
& $python -B examples\taskflow\run_handoff_demo.py switch-to-agy $demo
$target = Join-Path $demo 'taskflow'
& $python -B -X utf8 -m agentnexus.interfaces.cli review --workspace $target
```

Başarılı çalıştırmada `run_id` değişmez, Backend bir kez çalışır ve Git HEAD’i, indeks ve yerel düzenlemeler korunur. **5 pytest testi geçer.** `review` çıktısı `waiting_for_approval`, `approval_current: true` ve `test_run.exit_code: 0` gösterir. JUnit raporu `$demo\pytest.xml`, yerel devam metni `$target\HANDOFF.md` dosyasındadır. Antigravity değerlendirmesi başarısız olursa demo durur ve sağlayıcı hatasını bildirir.

### Paylaşılabilir canlı sonuç özeti

0.1.0 için temiz Windows kurulumundaki canlı devir 23,22 saniyede tamamlandı ve sağlayıcı tekrarı yapılmadı. Backend bir kez çalıştı ve beş gerçek pytest testi inceleme ekranına yansıdı.

| CLI | Girdi | Çıktı | Toplam |
| --- | ---: | ---: | ---: |
| Codex 0.177.4 | 4.323 | 47 | 4.370 |
| Antigravity 1.5.30 | 12.574 | 270 | 12.844 |
| Birikimli | 16.897 | 317 | 17.214 |

25.000 token bütçesinden 7.786 token kaldı. Bu sayılar ölçülen tek koşuya aittir.

### Test dublörleri ve açık canlı kontroller

- **Otomatik geçiş.** OpenAI uyumlu sağlayıcı dublörleri, simüle edilen kota hatasından sonra AgentNexus’un sıradaki hazır sağlayıcıyı aynı çalıştırmada seçtiğini ve tokenları birikimli tuttuğunu doğrular. Ayrı Antigravity dublör testleri taşınabilir devir, yerel konuşma devamı ve hata senaryolarını kapsar.
- **Açık canlı kontroller.** Antigravity’de `--conversation` ile aynı yerel konuşmanın sürdürülmesi ve gerçek kota kesintisi açık. Claude Code, Cursor Agent ve GitHub Copilot CLI için oturum açılmış uçtan uca canlı devir doğrulamaları da bekliyor.

```powershell
$pytestTemp = Join-Path $env:TEMP ('agentnexus-pytest-' + [guid]::NewGuid().ToString('N'))
& $python -B -m pytest -q --basetemp $pytestTemp tests\test_handoff.py tests\test_antigravity.py
```

[Diğer TaskFlow demoları](examples/taskflow/README.md)

## Yerel MCP · Reviewer Git durumu

Tek araç `git_status`, başlatırken seçilen hedef reponun değişen yollarını ve iki karakterli Git durum kodlarını döndürür. Varsayılan oturum rolü Reviewer’dır ve araç için Reviewer manifestinde `read` izni gerekir. Rol ve hedef repo MCP isteğiyle değiştirilemez. Git durumu alt modül taraması ve indeks yazımı kapalı olarak okunur. [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) · [Git durum kodları](https://git-scm.com/docs/git-status#_short_format)

AgentNexus kökünden, anahtarsız devir için yukarıda hazırlanmış `$offlineDemo` kopyasını kullanın. Başka bir hedef Git reposu için önce `agentnexus init --workspace <repo-kökü>` çalıştırın ve örnekteki `$target` atamasını o kökle değiştirin.

```powershell
$target = $offlineDemo
& $python -m agentnexus.interfaces.cli mcp git-status --workspace $target
```

Örnek sonuç `{"changes":{"README.md":" M","taskflow/api.py":"A "}}`. Kendi MCP istemcinizden aynı aracı çağırmak için sunucu komutunu `python -m agentnexus.interfaces.cli mcp serve --workspace <repo-kökü>` olarak yapılandırın ve `git_status` aracını `{}` ile çağırın.

### Araç tamamlanma hook’u

`git_status` çalıştıktan sonra hook mevcut SQLite olay kaydına araç adını, ajan rolünü, milisaniye cinsinden süreyi ve araç durumunu yazar. Araç argümanları ve ham Git çıktısı kayda girmez. Son olayları görmek için aynı hedefi kullanın.

```powershell
& $python -m agentnexus.interfaces.cli mcp events --workspace $target --limit 5
```

Örnek kayıt `{"kind":"tool_completed","tool_name":"git_status","agent_role":"reviewer","duration_ms":42,"status":"succeeded"}`. Araç durumları `succeeded`, `denied` ve `failed` olabilir. Hook hatasında araç yanıtı korunur ve ayrı bir `tool_hook_failed` olayı yazılır. SQLite hata olayını da alamazsa yalnızca güvenli olay metadatası stderr’e yazılır.

## Documentation · README kullanım bölümü

`readme-usage` skill’i hedef reponun kökündeki `README.md` dosyasına kısa bir `## Usage` bölümü ekler. Documentation manifesti skill’i `skills` listesinde yetkilendirir. İş akışı adımı `kind: skill`, `skill: readme-usage` ve `writable_paths: [README.md]` alanlarını kullanır. Kullanım metni adımın `content` alanından gelir.

AgentNexus kökünden TaskFlow’un geçici bir kopyasında çalıştırın.

```powershell
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$demo = Join-Path $env:TEMP ('agentnexus-readme-' + [guid]::NewGuid().ToString('N'))
& $python -B -c "import sys; from pathlib import Path; sys.path.insert(0, 'examples/taskflow'); from run_demo import prepare_demo; prepare_demo(Path(sys.argv[1]))" $demo
& $python -B -m agentnexus.interfaces.cli run 'Update README only' --workspace $demo
git -C $demo diff -- README.md
```

Sonuçta Documentation adımı `readme-usage` skill’iyle tamamlanır. Değişiklik `README.md` ile sınırlıdır ve Backend ile QA çalışmaz. Aynı bölümü yeniden çalıştırmak ikinci bir kopya eklemez. Var olan `## Usage` başlığı farklı içerik taşıyorsa düzenleme durur ve mevcut metin korunur.

Başka bir hedefte `init` çalıştırdıktan sonra [skill YAML’ını](examples/taskflow/.agentnexus/skills/readme-usage.yaml) `.agentnexus/skills/` dizinine, [Documentation manifestini](examples/taskflow/.agentnexus/agents/documentation.yaml) `.agentnexus/agents/` dizinine kopyalayın. [README tarifini](examples/taskflow/.agentnexus/workflows/readme.yaml) `.agentnexus/workflows/` dizinine alın ve `content` değerini o projeye göre değiştirin. Hedef README’nin UTF-8 olması gerekir.
