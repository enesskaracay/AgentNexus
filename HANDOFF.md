# AgentNexus devralma kaydı

## Görev ve kapsam

AgentNexus, görevleri rollere ve izinli araçlara göre yürüten Python tabanlı bir coding-agent orkestrasyon projesidir. İlk sürüm 0.1.0 tamamlandı. Bu dosya doğrulanmış mimariyi, testleri ve açık canlı sağlayıcı kontrollerini kaydeder. Tarihsel aşama notları geçmiş ilerlemeyi anlatır; aşağıdaki hesaplar arası devir ve güncel sıradaki adım bölümleri esas alınmalıdır.

## Başka ChatGPT Plus hesabıyla devralma · 16 Aralık 2026

- Bu sohbetin geçmişi başka ChatGPT hesabına otomatik aktarılmaz. Proje bağlamı için önce bu dosyayı, sonra [ana README’yi](README.md) okuyun. Mimari gerektiğinde [workflow planlayıcısını](src/agentnexus/orchestration/workflow.py) inceleyin.
- Şu anki Git durumu: `main` dalının HEAD’i `0e2cb3d` ve `origin/main` ile eşit. Bu handoff güncellemesi commit edilmedi; çalışma ağacındaki tek değişiklik `HANDOFF.md`. `pyproject.toml` sürümü `0.1.0`. GitHub deposu private kalıyor.
- Yeni hesap aynı bilgisayardaki yerel kopyayı kullanabiliyorsa onu açıp önce `git status --short --branch` çalıştırsın ve var olan değişiklikleri korusun. Yeni klon gerekiyorsa kullanıcı mevcut GitHub hesabıyla private depoya erişim sağlamalıdır. ChatGPT Plus erişimi GitHub repo izni vermez. Repo görünürlüğünü değiştirmeyin.
- Kullanıcı henüz sonraki kodlama görevini belirtmedi. Devir notlarını okuyup mevcut durumu özetleyin, ardından kullanıcıdan sıradaki somut görevi alın. Varsayılan olarak 0.1.0 kapsamını genişletmeyin.

Yeni hesapta başlangıç mesajı olarak bunu kopyalayabilirsiniz:

> AgentNexus projesine bu depodan devam edeceğim. Önce HANDOFF.md’yi ve README.md’yi oku. Yerel kopya açıksa git durumunu kontrol et ve mevcut değişiklikleri koru; private GitHub deposuna erişim yoksa benden mevcut hesabımla erişim sağlamamı iste. HANDOFF.md’deki doğrulanmış durumu ve açık işleri kısaca özetle. Proje 0.1.0 olarak bırakıldı; henüz yeni bir kodlama görevi vermedim, bu yüzden değişiklik yapmadan benden sıradaki görevi bekle. Depoyu public yapma.

## Son doğrulanan durum

### 0.1.0 ilk sürüm doğrulaması

**14 Aralık 2026.** `2993d4d` kaynak arşivi `.git`, sanal ortam veya önceki demo kaydı içermeyen geçici bir Windows dizinine açıldı. [Ana README’deki kurulum](README.md#windows-kurulumu-ve-anahtarsız-demolar) ile yeni bir sanal ortam oluşturuldu ve `pip install -e '.[dev,mcp]'` çalıştırıldı. `pip check` geçti. Venv oluşturma, kurulum ve bağımlılık kontrolü toplam **64,49 saniye** sürdü. README’ye anahtarsız TaskFlow, `manual → fake` devri ve MCP hedefini yeniden kullanma adımları eklendi.

| Tür | Kontrol | Tamamlanan | Tekrar | Süre | Doğrulanan sonuç |
| --- | --- | ---: | ---: | ---: | --- |
| Anahtarsız | TaskFlow | 1/1 | 0 | 5,66 sn | 5 pytest, onay bekliyor |
| Anahtarsız | `manual → fake` | 1/1 | 0 | 7,47 sn | Aynı çalıştırma, 5 pytest, güncel inceleme |
| Yerel | Reviewer MCP `git_status` | 1/1 | 0 | 4,44 sn | İş ağacı ve indeks aynı, başarılı hook olayı |
| Anahtarsız | Documentation `readme-usage` | 1/1 | 0 | 3,56 sn | Yalnızca `README.md`, tek Documentation adımı |
| Dublör | Codex → Antigravity | 1/1 | 0 | 7,20 sn | Aynı çalıştırma, Git korunuyor, 5 gerçek pytest |
| Canlı | Codex → Antigravity | 1/1 | 0 | 23,22 sn | Elle geçiş, Backend bir kez, Git korunuyor, 5 gerçek pytest |

- Süreler hazırlık ve sonuç kontrolünü içeriyor. Tekrar, aynı sağlayıcının aynı koşuda yeniden çağrılması anlamında kullanıldı. `manual` adımındaki beklenen çıkış kodu `1` ve sonraki `resume` aynı çalıştırmanın parçası. Anahtarsız uygulama koşuları sıfır model tokenı kaydetti.
- Gerçek Codex 0.177.4 **4.323 girdi**, **47 çıktı**, **4.370 toplam**. Gerçek Antigravity 1.5.30 **12.574 girdi**, **270 çıktı**, **12.844 toplam**. Her ikisi sıfır önbellek okuması bildirdi. İki sağlayıcı denemesi tamamlandı, **17.214 toplam** ve 25.000 tokenlık demo bütçesinden **7.786 kalan** kaydedildi. Varsayılan bütçe 8.000 token. Dublör koşusunda iki çağrı **4.399** ve **12 sentetik token** bildirdi. Bu sayılar canlı kullanıma dahil değil.
- İlk genel test komutunda pytest, önceki bir Windows oturumundan kalan ortak `pytest-of-*` dizinine erişemedi ve 91 test kurulumda durdu. README’nin test komutuna her çalıştırmada yeni bir `--basetemp` yolu eklendi. Aynı temiz kurulumda bir yeniden çalıştırmayla **99 passed in 171.50s** görüldü. `git diff --check` temiz. Bu doğrulama kapsamında **0.1.0 sürüm engeli bulunmadı**.
- Ölçüm özetleri `%TEMP%\agentnexus-release-ebf224ffd484\` altındaki `offline-evidence.json`, `double-evidence.json` ve `native-evidence.json` dosyalarına kaydedildi.
- **Açık canlı doğrulamalar.** Antigravity’nin aynı yerel konuşmayı `--conversation` ile sürdürmesi ve gerçek kota kesintisi. Varsayılan 8.000 tokenla ikinci canlı model değerlendirmesinin sığdığı bir Codex → Antigravity koşusu. Claude Code, Cursor Agent ve GitHub Copilot CLI için oturum açılmış uçtan uca devirler. Otomatik geçiş ve simüle kota davranışları dublörlerle doğrulanıyor.

### Documentation için taşınabilir README skill’i

**14 Aralık 2026.** [Documentation manifesti](examples/taskflow/.agentnexus/agents/documentation.yaml) `readme-usage` skill’ini yetkilendiriyor. [Skill YAML’ı](examples/taskflow/.agentnexus/skills/readme-usage.yaml) mevcut `.agentnexus/skills/` dizininden yükleniyor. [README iş akışı](examples/taskflow/.agentnexus/workflows/readme.yaml), aynı rol ve `README.md` yazma yoluyla skill’i çağırıyor. Projeye özel bölüm metni iş akışının `content` alanında. [Kullanım](README.md#documentation--readme-kullanım-bölümü)

- Planlayıcı skill’i manifest bağlaması, okuma ve yazma izinleri ve adımın yazılabilir dosyalarıyla birlikte doğruluyor. Düzenleme `ToolGateway` üzerinden yapılıyor. Skill kimliği çalıştırma planında ve hedefin `HANDOFF.md` dosyasında görünür. Skill tanımı da yeni iş akışı parmak izine dahil ediliyor. Skill kullanmayan tarifler önceki parmak izlerini koruyor.
- README’deki komutlar ayrı bir geçici TaskFlow kopyasında çalıştırıldı. `document-create-task` adımı `documentation` rolü ve `readme-usage` skill’iyle tamamlandı. Git farkı sadece `README.md` idi. Backend, QA ve test aşaması çalışmadı. Tekrar çalıştırma bölümü çoğaltmadı, CRLF satır sonları ve var olan metin korundu. Aynı skill YAML’ı ayrı bir hedefte başka kullanım metniyle çalıştı. Manifest bağı eksik olduğunda, skill dosyası eksik olduğunda veya izinli yol uyuşmadığında düzenleme başlamadan durdu.
- İş akışı ve Claude subprocess dublörüyle Documentation doğrulaması **15 passed in 22.02s**. Ayrı bir kontrolde YAML’daki başlığı değiştirmek hem yazılan başlığı hem tarif parmak izini değiştirdi. Çakışan mevcut başlıkta README korunarak işlem durdu. Daha önce kaydedilmiş TaskFlow öncelik checkpoint’inin tarif parmak izi eşleşti ve anahtarsız öncelik demosunda **5 passed in 0.02s** görüldü. Genel regresyon **99 passed in 171.18s** ve `git diff --check` temiz.

### İlk hook · MCP araç tamamlanma olayları

**14 Aralık 2026.** [Araç tamamlanma hook’u](src/agentnexus/interfaces/tool_hooks.py) yalnızca MCP `git_status` çağrısına bağlı. İzin denetimini ve Git okumasını kapsayan süre monoton saatten milisaniye olarak ölçülüyor. Mevcut SQLite `events` kaydına `tool_completed` türüyle araç adı, ajan rolü, süre ve araç sonucu yazılıyor. Araç girdisi, ham çıktı ve istisna metni bu kayda eklenmiyor.

- `0010_tool_events` migrasyonu görev geçişlerini aynı tabloda ve sıralarında koruyor. MCP olayları çalışma alanı düzeyinde tutuluyor ve bir görev çalıştırmasıyla ilişkilendirilmiyor. `agentnexus mcp events --workspace <repo-kökü>` yalnızca araç ve hook olaylarını gösteriyor. [README kullanımı](README.md#araç-tamamlanma-hooku)
- Normal olay yazımı başarısız olursa hook, araç sonucunu değiştirmeden `tool_hook_failed` olayı yazmayı dener. Bu ayrı olay özgün araç durumunu korur. SQLite’a iki yazım da başarısız olursa hata türü ve aynı dört alan stderr’e yazılır. Araç çağrısı tekrarlanmaz.
- Windows’ta MCP ve eski veritabanı yükseltme kontrollerinde **9 passed in 49.01s** görüldü. Gerçek MCP çağrısında başarı olayı ve izin reddi kaydedildi. SQLite yazım hatası enjekte edildiğinde Git yanıtı aynı kaldı, hata olayı ayrı yazıldı ve ham istisna metni kayda girmedi. İki yazım da reddedildiğinde stderr yedeği doğrulandı. Ayrı bir migration yükseltme ve geri alma kontrolünde geçiş kaydı ve dış anahtarlar korundu. Anahtarsız TaskFlow ve Codex → Antigravity dublörlü devir demoları beşer gerçek pytest testiyle tamamlandı. Tüm regresyon **94 passed in 169.67s**. `pip check` ve `git diff --check` temiz.

### İlk yerel MCP aracı · Reviewer Git durumu

**14 Aralık 2026.** [Yerel MCP sunucusu](src/agentnexus/interfaces/mcp.py), resmî Python SDK’sının stdio taşımasıyla tek `git_status` aracı sunuyor. Oturumu başlatan süreç hedef Git kökünü ve rolü belirliyor. Araç argüman kabul etmiyor ve yalnızca değişen yollar ile Git porcelain durum kodlarını döndürüyor. [README kullanımı](README.md#yerel-mcp--reviewer-git-durumu) · [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) · [MCP araçları](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

- Çağrı [ToolGateway](src/agentnexus/harness/tools.py) üzerinden geçiyor. Reviewer rolü ve manifestin mevcut `read` izni birlikte gerekiyor. Backend’in dosya okuma yetkisi bu aracı açmıyor. Rol ve repo çağrı parametrelerinden alınmıyor. SDK, `.[mcp]` ile isteğe bağlı kuruluyor. Sunucu yerel MCP istemcileri için `mcp serve`, doğrudan deneme için `mcp git-status` komutuyla kullanılabiliyor. Araç model adaptörlerinden veya varsayılan iş akışından otomatik çağrılmıyor.
- Git, sabit hedef çalışma ağacında opsiyonel indeks kilitleri, pager, fsmonitor, harici temizleme filtreleri ve alt modül taraması kapalıyken çalışıyor. Git standart girdisi MCP bağlantısından ayrılıyor. Bu ayarlarla Windows stdio oturumundaki Git beklemesi giderildi.
- `mcp` SDK `1.30.0` ve Git `2.49.0.windows.1` ile [altı MCP testi](tests/test_mcp.py) **6 passed in 27.01s** sonucunu verdi. Gerçek stdio bağlantısında tek araç listelendi. Backend, `read` izni olmayan Reviewer ve rol veya repo argümanı ekleyen çağrılar reddedildi. Başarılı çağrıdan sonra çalışma ağacı parmak izi, Git indeksi baytları ve indeksin değiştirilme zamanı aynı kaldı.
- Anahtarsız TaskFlow demosu `waiting_for_approval` durumuna ve **5 passed in 0.02s** sonucuna ulaştı. Codex → Antigravity devir demosu sağlayıcı dublörleriyle aynı çalıştırma kimliğini korudu ve beş gerçek pytest testi incelemeye ulaştı. Tüm regresyonda **92 passed in 160.21s** görüldü. `pip check` ve `git diff --check` temiz. Bu adımda model sağlayıcılarına yeni canlı çağrı yapılmadı.

### 25.000 token bütçesiyle canlı Codex → Antigravity devri

Tekrarlanabilir Windows komutları ve paylaşılabilir canlı sonuç özeti [ana README’ye](README.md#windows-demosu--canlı-codex--antigravity-devri) eklendi. [Demo çalıştırıcısının](examples/taskflow/run_handoff_demo.py) `start` ve `switch-to-agy` adımları geçici bir Windows dizininde sağlayıcı dublörleri ve beş gerçek TaskFlow testiyle doğrulandı. Devir ve Antigravity testlerinde `17 passed in 30.78s` görüldü. README’deki canlı sayılar aşağıdaki özgün koşudan geliyor.

**14 Aralık 2026.** Geçici TaskFlow kopyasında `Add task priority` görevi tamamlandı. 25.000 token sınırı yalnızca kopyanın `.agentnexus/config.toml` dosyasına yazıldı. Varsayılan 8.000 token sınırı ve çağrı öncesi bütçe kontrolü korundu.

| Gerçek CLI | Girdi | Çıktı | Önbellek okuması | Toplam | Kalan bütçe |
| --- | ---: | ---: | ---: | ---: | ---: |
| Codex 0.177.4 | 4.355 | 44 | 0 | 4.399 | 20.601 |
| Antigravity 1.5.30 | 12.618 | 304 | 0 | 12.922 | 7.679 |
| Birikimli | 16.973 | 348 | 0 | **17.321** | **7.679** |

- Codex’in değerlendirmesiyle Backend `implement-priority` adımı bir kez çalıştı. Geçici çalıştırıcı Backend adımından sonra checkpoint’i kaydetti ve çıktı. Devir ayrı bir komutla **elle tetiklendi**. İkinci süreç SQLite’tan aynı görev ve çalıştırmayı yükledi, taşınabilir checkpoint’i Antigravity’ye verdi ve `plan_workflow` için yeni değerlendirme aldı. Antigravity giriş ve kota yoklamalarından geçti, 20.601 kalan token karşısında 13.171 girdi tahmini ve 1.024 çıktı rezerviyle çağrı öncesi kontrolü geçti. Canlı Antigravity yanıtı doğrulandı ve Antigravity aynı çalıştırmanın son sağlayıcısı olarak kaydedildi.
- Codex ve Antigravity’nin yerel oturum sayaçları kullanım defteriyle eşleşti. Antigravity tek model yanıtı verdi. 358 baytlık AgentNexus istemi transkriptte CLI ekleriyle 780 bayttı. Önceki canlı Antigravity denemesine göre girdi 3.146, toplam 3.866 token düştü. CLI’nin bildirdiği 245 düşünme tokenı, 304 çıktı tokenının içinde. Kota kesintisi simüle edilmedi.
- Backend tekrarlanmadı. HEAD `77d6572`, indeks ve staged, unstaged ve untracked yerel işaretler korundu. Checkpoint sonrasında Backend dosyasına eklenen yerel satır da korundu. İş akışının değiştirdiği dosyalar `taskflow/api.py` ve `tests/test_priority.py` ile sınırlı kaldı. Antigravity değerlendirmesinden sonra AgentNexus QA, pytest ve incelemeyi tamamladı. Gerçek pytest **5 geçti**. Çalışma alanı kilidi bırakıldıktan sonra ayrı `review` komutuyla aynı çalıştırmada çıkış kodu `0`, `approval_current=true`, testin checkpoint özetiyle eşleşmesi ve `waiting_for_approval` durumu doğrulandı. Otomatik commit veya push yapılmadı.
- Kanıt dizini `.venv/taskflow-agy-live-1d34735771/`. `paused-proof.json` Backend checkpoint’ini, `final-run.json` aynı çalıştırmanın son durumunu, `native-counters.json` kaynak sayaçları, `review.json` inceleme çıktısını ve `pytest.xml` gerçek test raporunu içeriyor. Codex ve Antigravity adımlarının araç çalıştırma süreleri sırasıyla 7,24 ve 12,91 saniyeydi. Bu süreler elle tetiklenen geçişin bekleme aralığını içermez.

### Antigravity girdi incelemesi ve çağrı öncesi bütçe kontrolü

**14 Aralık 2026.** Eski canlı çalıştırma için AgentNexus checkpoint’i ve Antigravity CLI 1.5.30 oturumunun yerel transkripti karşılaştırıldı. CLI iki model çağrısı kaydetti.

| Eski Antigravity oturumu | Bildirilen girdi | Bildirilen önbellek okuması | Bildirilen çıktı | Bildirilen toplam |
| --- | ---: | ---: | ---: | ---: |
| İlk değerlendirme | 12.813 | 0 | 800 | 13.613 |
| CLI’nin `finish` biçimlendirme turu | 2.951 | 10.764 | 224 | 3.175 |
| Toplam | 15.764 | 10.764 | 1.024 | 16.788 |

- Transkriptteki ilk 1.019 baytlık kullanıcı mesajının 597 baytı AgentNexus’tan geldi. Bunun 219 baytı değerlendirme talimatı, 287 baytı checkpoint JSON’u ve kalanı hedef, adım, düzeltme alanı ve JSON yapısıydı. CLI bu mesajın önüne ve sonuna toplam 422 bayt ekledi. AgentNexus ayrıca CLI’ye 243 baytlık çıktı şeması verdi ve CLI ilk yanıttan sonra 279 baytlık bir `finish` mesajı üretti. Repo dosyalarının içerikleri AgentNexus istemine girmedi. Sistem bağlamının ve araç tanımlarının kesin token payı transkriptte ayrı sayaç olarak görünmüyor. Bayt ölçümleri token kotalarına çevrilmedi. Önbellek okuması ayrı kaydedildi ve CLI’nin **16.788** toplamına yeniden eklenmedi. [Headless çıktı ve kullanım sayaçları](https://antigravity.google/docs/cli/headless/) · [Etkileşimli bağlam paneli](https://antigravity.google/docs/cli/commands/context)
- Adaptör ilk mesajı **597 bayttan 358 bayta** düşürdü. Hedef, değerlendirilecek adım, tamamlanan ve kalan adımlar ile atanmış dosya yolları korunuyor. Git HEAD değerleri AgentNexus’un yerel denetiminde kalıyor. CLI’ye şema verilmediği için gözlenen `finish` biçimlendirme turunu doğuran mekanizma devreden çıkarıldı. Terminal `response` alanı `StepResult` şeması ve istenen tam adımla doğrulanıyor. Yeni biçimin gerçek Antigravity token tasarrufu henüz ölçülmedi.
- Kurulu CLI yardımında ve resmî CLI referansında tam girdi sayacı veya model çıktısı için token üst sınırı bulunamadı. `usage --json` hesap kotasını gösteriyor. `1.5.30` için çağrı öncesi hesap önceki ilk model çağrısının 12.813 bildirilmiş girdi tokenını başlangıç payı olarak alıyor, yeni mesajın UTF-8 bayt sayısını ihtiyat payı olarak ekliyor ve çıktı için 1.024 token ayırıyor. Başlangıç payı eski istemi de içeriyor ve tek sürüm/oturum gözlemine dayanıyor. Başka sürümlerde yalnızca görünür mesajın baytları ve çıktı rezervi kullanılıyor. Model, hesap ayarları ve oturum geçmişi bu tahmine dahil edilemiyor. Bu rezerv CLI’nin uyguladığı bir sınır değil. Gerçek kullanım ancak yanıt veya tamamlanan akış adımları geldiğinde hesaplanabiliyor. İşlem yarıda kesilir ve sayaç dönmezse kesin kullanım bilinmiyor. Yerel konuşma devamında bütün oturumun toplamı yerine, CLI’nin o akışta bildirdiği tamamlanmış adımlar sayılıyor. [CLI referansı](https://antigravity.google/docs/cli/reference/) · [Kota sorgusu](https://antigravity.google/docs/cli/commands/usage/)

**Yeni canlı TaskFlow koşusu.** Backend adımından sonra checkpoint alındı. Geçici kopyada 8.000 token bütçesi korundu. Codex 4.351 girdi, 47 çıktı ve toplam **4.398 token** bildirdi. Önbellek okuması ve yazması sıfırdı. Kalan bütçe **3.602 token**.

- Antigravity 1.5.30 giriş, yetenek ve kota sorgusu yoklamalarını geçti. Geçiş **elle tetiklendi**. Aynı görev ve çalıştırma kimliğinde yapılan model denemesi ön kontrolde `budget_exhausted` ile durdu. Hesaplanan 13.171 girdi tahmini ve 1.024 çıktı rezervi, kalan 3.602 tokenı aştı. Antigravity model süreci açılmadı, model oturumu ve kullanımı oluşmadı. Kota kesintisi simüle edilmedi.
- Gerçek pytest ve inceleme bağlantısını bağımsız doğrulamak için aynı çalıştırma, kayıtlı Codex değerlendirmesiyle elle sürdürüldü. Backend toplam bir kez çalıştı. HEAD, indeks, staged, unstaged ve untracked işaretler ile checkpoint sonrasında Backend dosyasına eklenen yerel satır doğrulandı. QA sonrası gerçek pytest **5 geçti**, çıkış kodu `0` ve `review` çıktısında `approval_current=true`. Bu sonuç yerel devam akışını doğruluyor. Antigravity ile yeni biçimde başarılı canlı model devri açık.
- Geçici kanıt dizini `.venv/taskflow-agy-budget-f655315dfd/`. `paused-proof.json` checkpoint’i, `preflight-proof.json` bütçe reddini, `evidence.json` inceleme sonucunu ve `pytest.xml` gerçek test raporunu içeriyor. Uçtan uca kontroller 16,97 saniye sürdü. Geçici Windows profilindeki Antigravity ve devir testlerinde `17 passed in 30.39s`, tüm regresyonda `86 passed in 112.96s` görüldü. Ana depodaki önceki çalışma değişiklikleri korundu. Commit ve push yapılmadı.

### Canlı Codex → Antigravity devri

**14 Aralık 2026.** Ayrı TaskFlow kopyasında `Add task priority` görevi 8.000 token bütçesiyle denendi. Onaylı Windows hesap ortamında Antigravity 1.5.30 giriş, yetenek ve hesap kotası yoklamalarını geçti. Codex ve Antigravity için birer gerçek model çağrısı kaydedildi.

| Araç | Bildirilen girdi | Bildirilen çıktı | Bildirilen toplam | Birikimli kullanım | Kalan bütçe |
| --- | ---: | ---: | ---: | ---: | ---: |
| Codex | 4.363 | 45 | 4.408 | 4.408 | 3.592 |
| Antigravity | 15.764 | 1.024 | 16.788 | 21.196 | 0 |

- Codex değerlendirmesi kabul edildi. AgentNexus `implement-priority` adımını bir kez çalıştırdı ve Backend checkpoint’inde durdu. Backend dosyasına checkpoint sonrasında eklenen yerel satır dahil, staged, unstaged ve untracked işaretler, HEAD `77d6572` ve Git indeksi korundu.
- Geçiş **elle tetiklendi**. Standart `resume` kayıtlı değerlendirmeyi yeniden kullanıyor. Geçici doğrulama çalıştırıcısı aynı görev, çalıştırma, tamamlanan adımlar ve kullanım defteriyle AgentNexus’un devam API’sinden kalan adımlar için yeni bir Antigravity değerlendirmesi istedi. Tamamlanan Backend tekrar yürütülmedi. İki gerçek sağlayıcı denemesi aynı SQLite çalıştırmasına kaydedildi.
- Antigravity kullanım bildirimi, kalan 3.592 tokenı 13.196 token aştı. AgentNexus, çağrı döndükten sonra birikimli bütçeyi denetleyerek değerlendirmeyi `budget_exhausted` ile reddetti. Sağlayıcı kota kesintisi simüle edilmedi. Kalan QA, pytest ve inceleme adımları yürütülmedi. Ayrı `review` kontrolünde `test_run=null` ve `approval_current=false` görüldü.
- Geçici kanıt dizini `.venv/taskflow-live-devir-6dd8f20e2c/`. `paused-proof.json` durdurulan checkpoint’i, `evidence.json` son durumu, `taskflow/HANDOFF.md` kopyalanabilir devam metnini içerir. Ana depoda bu kayıt güncellendi ve önceki kod değişiklikleri korundu. Commit ve push yapılmadı.

### Codex bağlam ve token incelemesi

**14 Aralık 2026.** Özgün TaskFlow çalıştırması Codex oturum kaydıyla karşılaştırıldı. Dar kapsamlı doğrulama ayrı bir çalıştırma ve Codex oturumunda yapıldı.

| Gerçek Codex koşusu | Girdi toplamı | Önbellekten okunan girdi | Önbelleksiz girdi | Önbelleğe yazılan girdi | Çıktı | Toplam |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Özgün | 57.078 | 42.624 | 14.454 | 0 | 278 | 57.356 |
| Dar kapsamlı | 4.355 | 0 | 4.355 | 0 | 43 | 4.398 |

- Özgün oturumun dört model çağrısının ayrı toplamları 14.179, 14.264, 14.402 ve 14.511 tokendı. Bunların toplamı terminal kullanımına ve SQLite’taki tek kullanım satırına eşit. Önbellekten okunan 42.624 token 57.078 girdinin içinde. Eski SQLite kaydı bu kırılımı saklamadığı için sayı doğrudan kaynak oturumdan doğrulandı. Ayrıca kurulu Codex 0.177.4’ün terminal olayının yerel Codex oturumu sürdürülünce birikimli sayaç taşıyabildiği kaynak kodda doğrulandı. [Codex 0.177.4 sayaç uygulaması](https://github.com/openai/codex/blob/rust-v0.177.4/codex-rs/exec/src/event_processor_with_jsonl_output.rs) · [Önbellek sayımı](https://developers.openai.com/api/docs/guides/agents-api/observability)
- AgentNexus eski isteme hedef ve adımın yanında tamamlanan ve kalan adımları, iki HEAD değerini, değişen yolları ve atanmış yolları koymuştu. Dosya içerikleri doğrudan bu isteme eklenmedi. Codex, geçici TaskFlow reposunun `AGENTS.md` içeriğini kendisi bağlama aldı ve varsayılan geliştirici/araç talimatlarını ekledi. Üç başarısız araç çağrısında `ARCHITECTURE.md`, `TASKS.md`, `HANDOFF.md`, `.agentnexus/workflows/task-priority.yaml`, `taskflow/api.py` ve `tests/test_api.py` okunmaya çalışıldı. Çağrılar dosya içeriği döndürmedi. İlk model çağrısı bile 14.101 girdi tokenı kullanmıştı. [Codex proje talimatlarının keşfi](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- [Codex adaptörü](src/agentnexus/coding_tools/codex.py), AgentNexus adım değerlendirmesini repo dışındaki geçici dizinde, kısa değerlendirme talimatıyla ve dosya eki olmadan açıyor. Bağlam hedef, adım ve varsa kalan, tamamlanan ve atanmış adım metadatasıyla sınırlı. Proje talimatları ve beceri kataloğu yüklenmiyor. Kabuk, uygulama, eklenti, bellek ve hedef araçları kapalı. Araç olayı sonucu reddettirir. AgentNexus checkpoint’i korunur ve her değerlendirme yeni bir Codex oturumuna gider. `0009_token_cache` migrasyonu önbellek okuma ve yazma sayılarını saklar ve bütçeye yeniden eklemez. [Codex yapılandırması](https://learn.chatgpt.com/docs/config-file/config-reference)
- Gerçek dar TaskFlow denemesinde 8.000 token sınırı korundu ve geçici kopya tek model denemesiyle sınırlandı. Kaynak oturumda bir model çağrısı, sıfır araç çağrısı ve sıfır repo talimatı görüldü. SQLite satırı 4.355 girdi, 43 çıktı ve toplam 4.398 token gösterdi. Toplam önceki denemeden yaklaşık %92,3 düşük. `review` çıktısında `5 passed in 0.02s` ve `approval_current=true` doğrulandı. HEAD, indeks ve önceden hazırlanmış, hazırlanmamış ve izlenmeyen yerel işaretler korundu.
- Antigravity’ye canlı devir bu adımda yapılmadı. Özgün checkpoint ve 57.356 tokenlık defteri korundu. Çalıştırma bazında toplam bütçe uygulandığı için özgün çalışma, mevcut 8.000 sınırıyla sağlayıcı değişiminde de yeni model çağrısı başlatamaz. Dar deneme ayrı bir çalıştırma ve bütçeyi değiştirmeden tamamlandı.
- Geçici Windows profilinde devir ve sağlayıcı odak koşusu `22 passed in 22.90s`, genel regresyon `83 passed in 118.57s` sonucunu verdi. `git diff --check` temiz.

### Araçlar arası TaskFlow devri

**14 Aralık 2026.** AgentNexus `main` dalı `77d6572` commit’indeydi ve başlangıçta çalışma ağacı temizdi. TaskFlow kopyaları var olan yerel commit’ten geçici Git depolarına hazırlandı. Yeni commit ve push oluşturulmadı. Ana depoda bu devir kaydı güncellendi.

| Gerçek CLI | Yoklama ve açık koşul |
| --- | --- |
| Codex 0.177.4 | `CODEX_HOME` mevcut hesap dizinine açıkça ayarlanınca giriş, salt okunur yapılandırılmış çalışma ve kimlikle devam seçenekleri doğrulandı. |
| Antigravity 1.5.30 | Gerekli headless, şema ve izin seçenekleri bulundu. `agy login --status` giriş olmadığını bildirdi. |
| GitHub Copilot 1.0.125 | Gerekli seçenekler bulundu. Kimlik doğrulama yoklaması giriş olmadığını bildirdi. |
| Cursor Agent | PATH’te Agent CLI bulunamadı. Yerel Agent CLI kurulumu ve oturum doğrulaması açık. |
| Claude Code | PATH’te CLI bulunamadı. Kurulum ve oturum doğrulaması açık. |

**Canlı Codex.** TaskFlow’daki `Add task priority` görevi başlatıldı. Sandbox içindeki ilk işlem Codex durum dizinine erişemedi. Onaylı yeniden denemede yalnızca erişilebilir geçici TaskFlow kopyasına yönelik bir Git sahiplik istisnası kullanıldı. Gerçek model denemesi 15,061 saniyede 57.078 girdi ve 278 çıktı olmak üzere 57.356 token bildirdi. AgentNexus’un 8.000 token bütçesi, sağlayıcının kota durumundan bağımsız olarak, değerlendirmeyi Backend’den önce durdurdu. Daha yüksek bütçeyle model çağrısı tekrarlanmadı. Aynı görev ve çalıştırma kimliğiyle `pause`, `handoff` ve `review` çalıştı. HEAD, indeks ve yerel işaret dosyaları korundu. Canlı incelemede test sonucu henüz yoktu. İkinci hazır araç bulunamadığından canlı araçlar arası devir açık.

**Dublör ve gerçek test kanıtı.**

- Backend sonrasında checkpoint’e alınan TaskFlow çalıştırması aynı görev ve çalıştırma kimliğiyle devam etti. `switch-provider agy` seçimi sıradaki model adımı için kaydedildi. Hazır model değerlendirmesi yeniden kullanıldığı için ikinci CLI çağrısı yapılmadı. Backend yalnızca bir kez yürütüldü. Checkpoint sonrasındaki yerel kod notu, HEAD, indeks, staged, unstaged ve untracked işaretler korundu. `review` ekranında gerçek pytest sonucu `5 passed in 0.02s` ve güncel onay kanıtı görüldü.
- Ayrı bir çalıştırmada Codex dublörü **simüle kota kesintisi** döndürdü. Model adımı tamamlanmadan duraklatılan çalışma aynı görev ve çalıştırma kimliğiyle Antigravity dublörüne geçti. Yerel farklar, HEAD ve indeks korundu. AgentNexus kalan adımları ve gerçek pytest’i yürüttü. `review` ekranı çıkış kodu 0, güncel Git doğrulaması ve `approval_current=true` gösterdi. Antigravity koşusunda ham pytest çıktısı gizlilik ayarı gereği saklanmadı.

Canlı Codex devir paketi `.venv/handoff-check-ce411f9b80/live-codex/HANDOFF.md` altında tutuluyor. Öncelikli canlı ikili için Antigravity girişi ve Codex değerlendirmesinin TaskFlow kopyasındaki token bütçesine sığması gerekiyor.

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
- Aşama 5’te [Codex adaptörü](src/agentnexus/coding_tools/codex.py) JSONL, yapılandırılmış çıktı ve aynı profilin kayıtlı Codex oturumuyla devamı ekledi. Token incelemesinden sonra AgentNexus değerlendirmeleri, taşınabilir checkpoint’le beslenen yeni Codex oturumlarını kullanıyor. Dosya değişiklikleri AgentNexus’un görev yollarıyla sınırlandırdığı iş akışından yürütülüyor. [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive)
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

Codex seçimini etkinleştirmek için hedef `.agentnexus/providers.yaml` içindeki `providers` listesine `id: codex` ve `kind: codex` olan bir profil ekle. `resume --provider codex` yerel CLI girişini ve izin desteğini yoklar. Model adımı açıksa AgentNexus checkpoint’inden yeni bir değerlendirme başlatır. Manuel yol için `resume --provider manual` paketi yayımlar.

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

- Aşama 5 başlangıcında `main`, `cc2fe0d` commit’indeydi. Aşama 6, Aşama 5’in değişikliklerini içeren `42bb4d9` üzerinden başladı. Uçtan uca doğrulamalar ayrı geçici Git depolarında yapıldı.
- Bu dosya AgentNexus geliştirme devrini taşır. Ürünün hedef Git deposunda oluşturduğu Markdown, o hedefteki son çalıştırmayı taşır.

## Sıradaki adım

Bu devir için bekleyen yeni bir kodlama talebi yok. Kullanıcı yeni hedefi belirlediğinde önce temiz/korunması gereken Git durumunu kontrol et ve görevi o kapsamla sınırla.

İleride canlı sağlayıcı doğrulaması istenirse açık kalanlar: Antigravity’nin aynı yerel konuşmayı sürdürmesi ve gerçek kota kesintisi; varsayılan 8.000 token bütçesinde başarılı Codex → Antigravity geçişi; oturum açılmış Claude Code, Cursor Agent ve GitHub Copilot CLI ile uçtan uca gerçek görev devri. Dublör sonuçlarını canlı doğrulama olarak raporlama.

Kullanıcı ileride public yayın isterse önce lisans kararını ve `v0.1.0` etiketinin gerekip gerekmediğini netleştir. Şu an repo private; bu handoff güncellemesi commit veya push için talimat değildir.

## Güncelleme kuralı

Her doğrulanmış adımın ardından biten işi, ilgili dosyaları, çalıştırılan kontrolleri, açık hataları ve sıradaki somut adımı bu dosyaya yaz. Test sonucunu komut çıktısından aktar. Bu kayıt bir sonraki ajanın sohbet geçmişi olmadan devam edebilmesi için yeterli olmalı.
