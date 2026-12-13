# AgentNexus devralma kaydı

## Görev ve kapsam

Cursor’un başlattığı AgentNexus çekirdeğini tamamla. Bu oturum için kullanıcı, Windows’ta API anahtarsız çalışan `init` → `run` akışını, kalıcı SQLite checkpoint’ini ve sonraki ajanın okuyabileceği güncel bir Markdown kaydını onayladı.

Cursor’un [mimari planı](<C:/Users/EXCALIBUR/.cursor/plans/agentnexus_architecture_8a979b4b.plan.md>) tasarım referansıdır. Buradaki kayıt, çalışma alanında doğrulanan ilerlemeyi gösterir.

## Son doğrulanan durum

**13 Aralık 2026 — Aşama 1 tamamlandı.** Kurulu CLI ile Windows’ta geçici Git deposunda `init` ve `run` çalıştı. Sahte sağlayıcının işlediği görev `waiting_for_approval` durumuna geçti. Checkpoint ve run kaydı ikinci bir Python sürecinde SQLite’tan okundu.

## Tamamlanan işler ve dosyalar

- [CLI](src/agentnexus/interfaces/cli.py) `init` ve `run` komutlarını sunuyor. `init`, hedef kökteki bağlam dosyalarını ve `.agentnexus` altındaki dört rol manifestini, sağlayıcı yapılandırmasını ve yerel `.gitignore` dosyasını yalnızca eksik olduklarında oluşturuyor.
- [Görev döngüsü](src/agentnexus/application/run.py), [domain portları](src/agentnexus/domain/ports.py) ve [sahte sağlayıcı](src/agentnexus/providers/fake.py) tek bir görevi API anahtarı olmadan işliyor. Başarısız sağlayıcı çıktısında kalan adım checkpoint’te tutuluyor. `completed` durumuna geçiş `waiting_for_approval` durumundan başlıyor. Kullanıcının `approve` komutu sonraki aşamada eklenecek.
- [Git çalışma alanı](src/agentnexus/workspace/git.py) HEAD’i, indeksi, değişen yolları ve dosya SHA-256 değerlerini kaydediyor. Aynı HEAD altındaki commit edilmemiş dosya değişiklikleri parmak izine yansıyor. SQLite ve yan dosyaları parmak izinden çıkarılıyor.
- [SQLite kayıt katmanı](src/agentnexus/memory/sqlite.py) ve [ilk Alembic migrasyonu](src/agentnexus/memory/migrations/versions/0001_kernel.py) görev, çalıştırma, durum geçişleri ve checkpoint’i tek işlemde saklıyor. Son yazım başarısız olursa bu işleme ait kayıtlar geri alınıyor.

## Çalıştırma ve doğrulama

Proje içindeki `.venv` kullanıma hazır. Aşağıdaki örnekte `--workspace`, ilk commit’i bulunan bir hedef Git deposunu gösterir. `init` ilk commit’ten önce de çalışır.

```powershell
.\.venv\Scripts\agentnexus.exe init --workspace 'C:\hedef-repo'
.\.venv\Scripts\agentnexus.exe run 'Geliştirme isteğini incele' --workspace 'C:\hedef-repo'
.\.venv\Scripts\python.exe -B -m pytest -q --tb=short
```

- [Test seti](tests/test_kernel.py) sonucu `10 passed in 25.69s`. Mevcut dosyayı koruyan `init` tekrarı, eşzamanlı `init`, aynı HEAD altında değişen parmak izi, yeni süreçten checkpoint okuma ve SQLite işleminin geri alınması doğrulandı.
- Son stres denemesinde 24 geçici Git deposuna ikişer eşzamanlı `init` çağrısı yapıldı. 48 çağrının tamamı geçti. Kurulu `agentnexus.exe` üzerinden `run` da geçti.
- `agentnexus.exe --help` ve `pip check` başarılı. Geçici dizinde üretilen wheel içinde CLI ve Alembic migrasyon dosyaları doğrulandı.

## Kararlar ve çözülen hatalar

- Windows’ta SQLite yan dosyaları eşzamanlı oluşup silinirken `Path.resolve()` zaman zaman yanlış yol hatası döndürdü. Denetim `lstat` ile bileşen bazında sembolik bağlantı ve junction kontrolüne taşındı. Düzeltme son stres denemesini geçti.
- SQLite + SQLAlchemy + Alembic ve Typer kullanılıyor. Paket Python `>=3.11` gerektiriyor. Doğrulama Python 3.13.5 ve Git 2.49 üzerinde yapıldı.

## Git durumu ve dikkat noktaları

- Proje klasörü `C:\Users\EXCALIBUR\Desktop\AgentNexus`. Burada `.git`, `HEAD` ve proje commit geçmişi yok. Uçtan uca doğrulamalar ayrı geçici Git depolarında yapıldı.
- Proje kökündeki bu dosya geliştirme devrini taşır. Hedef repoda `init` ile oluşan `HANDOFF.md`, ilerideki çalışma kaydı ve Markdown üretimi için bir şablondur. Hedef repoda mevcut dosya varsa `init` onu korur.

## Sıradaki adım

Aşama 2’ye `ToolGateway` ve komut çalıştırıcısı portundan başla. Hedef Git deposunun yapılandırılmış test komutunu çalıştırıp stdout, stderr ve çıkış kodunu SQLite’a yaz. Reviewer için yazma çağrılarını yürütmeden engelle. Ardından süre ve deneme bütçesi, araç çağrısı başına checkpoint ve SQLite’tan hedef Markdown üretimi gelir. Mevcut anahtarsız akışı regresyon testi olarak koru.

## Güncelleme kuralı

Her doğrulanmış adımın ardından biten işi, ilgili dosyaları, çalıştırılan kontrolleri, açık hataları ve sıradaki somut adımı bu dosyaya yaz. Test sonucunu komut çıktısından aktar. Bu kayıt bir sonraki ajanın sohbet geçmişi olmadan devam edebilmesi için yeterli olmalı.
