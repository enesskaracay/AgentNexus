# AgentNexus devralma kaydı

## Görev ve kapsam

AgentNexus’u Cursor’un başlattığı mimariye göre aşama aşama geliştir. Kullanıcı, Aşama 1’den sonra çalışma süresince sonraki ajanın devralabileceği güncel bir Markdown kaydı istedi. Aşama 2’nin uygulanmasını da onayladı.

Cursor’un [mimari planı](<C:/Users/EXCALIBUR/.cursor/plans/agentnexus_architecture_8a979b4b.plan.md>) tasarım referansıdır. Buradaki kayıt, çalışma alanında doğrulanan ilerlemeyi gösterir.

## Son doğrulanan durum

**13 Aralık 2026 — Aşama 2 tamamlandı.** Gerçek pytest çıktısı, izin uygulaması, süre ve deneme bütçeleri, checkpoint geçmişi ve hedef repo için Markdown devralma çıktısı Windows’ta doğrulandı.

## Aşama 2 değişiklikleri

- [Yapılandırma](src/agentnexus/workspace/config.py), hedef `.agentnexus/config.toml` dosyasından test komutunu bir argüman dizisi olarak ve bütçe sınırlarını okur. Boş komutla Aşama 1’in çevrimdışı akışı çalışır. Var olan yapılandırma `init` tekrarında korunur.
- [Araç geçidi](src/agentnexus/harness/tools.py), izinleri dosyaya veya sürece erişmeden önce kontrol eder. Reviewer `read_text` ve `report` çağırabilir. Yazarlar yalnızca göreve verilen dosya yollarına yazabilir. Gerçek testleri ayrı harness profili, hedef deponun yapılandırdığı komutla çalıştırır.
- [Test çalıştırıcısı](src/agentnexus/harness/test_runner.py) hedef repo kökünde doğrudan süreç başlatır. Stdout, stderr, doğal çıkış kodu ve varsa zaman aşımı veya başlatma hatası kaydedilir. Başarısız testte `run_tests` kalan adım olarak saklanır ve CLI 1 döndürür.
- [Bütçe denetimi](src/agentnexus/harness/budget.py) varsayılan olarak iki sağlayıcı denemesi, 8.000 bildirilen token ve 120 saniye kullanır. Geçersiz yapılandırılmış model çıktısı için en fazla bir tekrar yapılır. Sahte sağlayıcı sıfır token bildirir. Gerçek modelin istek üzerindeki token ve süre sınırları Aşama 4’te adaptöre bağlanacak.
- [Çalıştırma akışı](src/agentnexus/application/run.py), girişte ve testten hemen önce SQLite checkpoint’i yazar. Test tamamlandığında son checkpoint, araç çağrısı ve test sonucu birlikte güncellenir. [Alembic 0002](src/agentnexus/memory/migrations/versions/0002_harness.py) önceki kayıtları koruyarak checkpoint geçmişini ve test tablolarını ekler. `run` mevcut kurulumun şemasını otomatik yükseltir.
- [Markdown üretimi](src/agentnexus/memory/markdown.py), SQLite’taki son checkpoint’ten hedef `HANDOFF.md` dosyasını oluşturur. Hedef kökte elle yazılmış `HANDOFF.md` varsa çıktı `.agentnexus/HANDOFF.md` altına gider. Markdown, test çıktısından alıntı içerir. Tam metin SQLite’ta saklanır.

## Aşama 1 temeli

- [CLI](src/agentnexus/interfaces/cli.py) `init` ve `run` komutlarını sunuyor. `init`, hedef kökteki bağlam dosyalarını ve `.agentnexus` altındaki dört rol manifestini, sağlayıcı yapılandırmasını ve yerel `.gitignore` dosyasını yalnızca eksik olduklarında oluşturuyor.
- [Görev döngüsü](src/agentnexus/application/run.py), [domain portları](src/agentnexus/domain/ports.py) ve [sahte sağlayıcı](src/agentnexus/providers/fake.py) tek bir görevi API anahtarı olmadan işliyor. Başarısız sağlayıcı çıktısında kalan adım checkpoint’te tutuluyor. `completed` durumuna geçiş `waiting_for_approval` durumundan başlıyor. Kullanıcının `approve` komutu sonraki aşamada eklenecek.
- [Git çalışma alanı](src/agentnexus/workspace/git.py) HEAD’i, indeksi, değişen yolları ve dosya SHA-256 değerlerini kaydediyor. Aynı HEAD altındaki commit edilmemiş dosya değişiklikleri parmak izine yansıyor. SQLite ve yan dosyaları parmak izinden çıkarılıyor.
- [SQLite kayıt katmanı](src/agentnexus/memory/sqlite.py) ve [ilk Alembic migrasyonu](src/agentnexus/memory/migrations/versions/0001_kernel.py) görev, çalıştırma, durum geçişleri ve checkpoint’i tek işlemde saklıyor. Son yazım başarısız olursa bu işleme ait kayıtlar geri alınıyor.

## Çalıştırma ve doğrulama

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

- Son [test seti](tests/test_kernel.py) sonucu `20 passed in 30.53s`. Gerçek pytest başarı ve hata çıktısı, test çalışırken SQLite’ta görülen ön checkpoint, eski şemanın yükseltilmesi, Reviewer’ın yazma ve test engeli, deneme ve token limitleri, hatalı komut yapılandırması ve hedefte elle yazılmış handoff’un korunması doğrulandı.
- Kurulu `agentnexus.exe` ile yapılan gerçek süreç denemesinde 4 saniyelik bütçe, 20 saniye bekleyen test komutunu durdurdu. Kısmi stdout ve stderr, `failed` durumu ve kalan `run_tests` adımı SQLite ve hedef handoff’ta doğrulandı. Komutun tamamı Windows’ta 5,41 saniye sürdü.
- `git diff --check` ve `pip check` temiz. Geçici dizinde üretilen wheel içinde iki Alembic migrasyonu, test çalıştırıcısı ve Markdown modülü doğrulandı.

## Kararlar ve çözülen hatalar

- Windows’ta SQLite yan dosyaları eşzamanlı oluşup silinirken `Path.resolve()` zaman zaman yanlış yol hatası döndürdü. Denetim `lstat` ile bileşen bazında sembolik bağlantı ve junction kontrolüne taşındı. Düzeltme son stres denemesini geçti.
- SQLite + SQLAlchemy + Alembic ve Typer kullanılıyor. Paket Python `>=3.11` gerektiriyor. Doğrulama Python 3.13.5 ve Git 2.49 üzerinde yapıldı.

## Git durumu ve dikkat noktaları

- Proje klasörü `C:\Users\EXCALIBUR\Desktop\AgentNexus`. Aşama 2 başlangıcında `main`, `a7fd1fb` commit’indeydi ve çalışma ağacı temizdi. Aşama 2 değişiklikleri yerel çalışma ağacında. Uçtan uca doğrulamalar ayrı geçici Git depolarında yapıldı.
- Bu dosya AgentNexus geliştirme devrini taşır. Ürünün hedef Git deposunda oluşturduğu Markdown, o hedefteki son çalıştırmayı taşır.

## Sıradaki adım

Aşama 3 için Orchestrator, Backend, QA ve Reviewer rollerini `.agentnexus/agents/*.yaml` manifestlerinden yükleyen registry’yi ekle. Orchestrator’ın planından görev sahipliği ve görev başına yazılabilir yolları çıkarıp mevcut `ToolGateway` ile uygula. `examples/taskflow` üzerinde Backend değişikliğini, QA’nın eklediği testi, harness’in gerçek pytest sonucunu ve salt okunur Reviewer raporunu tek bir anahtarsız demo ile doğrula. Mevcut `init` → `run` akışını regresyon testi olarak koru.

## Güncelleme kuralı

Her doğrulanmış adımın ardından biten işi, ilgili dosyaları, çalıştırılan kontrolleri, açık hataları ve sıradaki somut adımı bu dosyaya yaz. Test sonucunu komut çıktısından aktar. Bu kayıt bir sonraki ajanın sohbet geçmişi olmadan devam edebilmesi için yeterli olmalı.
