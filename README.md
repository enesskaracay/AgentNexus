# AgentNexus

AgentNexus, model değerlendirmelerini yerel Git çalışma alanına bağlı iş akışlarıyla yürütür. Checkpoint, sağlayıcı denemeleri ve test kanıtları aynı çalıştırmaya kaydedilir.

## Windows demosu · Canlı Codex → Antigravity devri

TaskFlow’a öncelik alanı ekleyen demo, Backend tamamlanınca durur. İkinci komutla devri **elle tetiklersiniz**. Antigravity aynı AgentNexus çalıştırmasında yeni bir değerlendirme yapar ve AgentNexus kalan QA, pytest ve inceleme adımlarını yürütür.

**Ön koşullar.** PowerShell, Python 3.11 veya üstü, Git ve `PATH` üzerinde yerel `codex.exe` ile `agy.exe` gerekir. Her iki CLI’da da oturum açık ve model kotası kullanılabilir olmalıdır. AgentNexus depo kökünde şu komutları çalıştırın.

```powershell
py -3 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -e '.[dev]'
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

Doğrulanan Windows koşusunda elle tetiklenen devir başarılı oldu. Backend bir kez çalıştı ve beş gerçek pytest testi inceleme ekranına yansıdı.

| CLI | Girdi | Çıktı | Toplam |
| --- | ---: | ---: | ---: |
| Codex 0.177.4 | 4.355 | 44 | 4.399 |
| Antigravity 1.5.30 | 12.618 | 304 | 12.922 |
| Birikimli | 16.973 | 348 | 17.321 |

25.000 token bütçesinden 7.679 token kaldı. Bu sayılar ölçülen tek koşuya aittir.

### Test dublörleri ve açık canlı kontroller

- **Otomatik geçiş.** OpenAI uyumlu sağlayıcı dublörleri, simüle edilen kota hatasından sonra AgentNexus’un sıradaki hazır sağlayıcıyı aynı çalıştırmada seçtiğini ve tokenları birikimli tuttuğunu doğrular. Ayrı Antigravity dublör testleri taşınabilir devir, yerel konuşma devamı ve hata senaryolarını kapsar.
- **Açık canlı kontroller.** Antigravity’de `--conversation` ile aynı yerel konuşmanın sürdürülmesi ve gerçek kota kesintisi açık. Claude Code, Cursor Agent ve GitHub Copilot CLI için oturum açılmış uçtan uca canlı devir doğrulamaları da bekliyor.

```powershell
& $python -B -m pytest -q tests\test_handoff.py tests\test_antigravity.py
```

[Diğer TaskFlow demoları](examples/taskflow/README.md)
