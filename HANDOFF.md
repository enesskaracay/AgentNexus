# AgentNexus devralma kaydı

## Görev ve kapsam

AgentNexus’u Cursor’un başlattığı mimariye göre aşama aşama geliştir. Kullanıcı, çalışma süresince sonraki ajanın devralabileceği güncel bir Markdown kaydı istedi ve Aşama 4’ün uygulanmasını onayladı.

Cursor’un [mimari planı](<C:/Users/EXCALIBUR/.cursor/plans/agentnexus_architecture_8a979b4b.plan.md>) tasarım referansıdır. Buradaki kayıt, çalışma alanında doğrulanan ilerlemeyi gösterir.

## Son doğrulanan durum

**13 Aralık 2026 — Aşama 4 tamamlandı.** Kurulu CLI yerel bir Chat Completions uç noktasından yapılandırılmış çıktı aldı. Özet, deneme ve token kaydı SQLite ve hedef `HANDOFF.md` üzerinden okundu. Son regresyon koşusunda 43 test geçti.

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

- Proje klasörü `C:\Users\EXCALIBUR\Desktop\AgentNexus`. Aşama 4 başlangıcında `main`, `5074900` commit’indeydi ve çalışma ağacı temizdi. Aşama 4 değişiklikleri yerel çalışma ağacında. Uçtan uca doğrulamalar ayrı geçici Git depolarında yapıldı.
- Bu dosya AgentNexus geliştirme devrini taşır. Ürünün hedef Git deposunda oluşturduğu Markdown, o hedefteki son çalıştırmayı taşır.

## Sıradaki adım

Aşama 5’te `handoff`, `pause` / `resume` ve `switch-provider` akışlarını kalıcı checkpoint’e bağla. Önce `handoff_required` ve kesilmiş `in_progress` kayıtlarını kullanarak kalan adımı ve çalışma ağacı farkını doğrula. Git tabanını, tamamlanan adımları ve kayıtlı model sonucunu devralma paketine taşı. Uygun sağlayıcı seçimi, manuel paket ve Codex adaptörü bu iş akışı üzerine eklenir. Önceki çalıştırmaların token defterini koru.

## Güncelleme kuralı

Her doğrulanmış adımın ardından biten işi, ilgili dosyaları, çalıştırılan kontrolleri, açık hataları ve sıradaki somut adımı bu dosyaya yaz. Test sonucunu komut çıktısından aktar. Bu kayıt bir sonraki ajanın sohbet geçmişi olmadan devam edebilmesi için yeterli olmalı.
