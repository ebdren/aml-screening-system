# AML Screening Demo

Checks a customer against the UN Security Council list, the official Egyptian list and an invented local list. Customers and deals are invented.

## تشغيل الديمو

1. نزّل Python 3.11 أو أحدث من python.org، وعلّم على "Add Python to PATH".
2. فك الضغط عن الملف.
3. Windows: دوس مرتين على `start_windows.bat`. Mac أو Linux: شغّل `./start_mac_linux.sh`.
4. أول مرة بتحتاج إنترنت وكام دقيقة. المتصفح هيفتح لوحده على http://127.0.0.1:8000

## الـ API keys (اختياري)

1. اعمل نسخة من `.env.example` وسمّيها `.env`.
2. حط فيها `ANTHROPIC_API_KEY` و `BROWSER_USE_API_KEY`.
3. اقفل الديمو وشغّله تاني.

ما تبعتش ملف `.env` لحد، وما تكتبش الـ keys في أي شات. الديمو شغال من غيرهم، والـ AI agent بس هو اللي محتاجهم.

## سيناريو العرض (10 دقايق)

1. ادخل كمدير BD. جرّب "عميل سليم"، وبعده "اسم بكتابة مختلفة"، وبعده "تطابق بالاسم والرقم".
2. ادخل كمسؤول AML. افتح "طابور المراجعة" وقرر حالة. جرّب تحفظ من غير سبب.
3. "سيناريوهات الديمو": شغّل "قايمة نزلت ناقصة"، وافتح "سجل الأخطاء".
4. شغّل "قايمة سليمة فيها عميل حالي"، وافتح "العملاء والإيقاف".
5. شغّل "خدمة المطابقة وقفت"، وافحص عميل. النتيجة مش هتبقى "سليم".
6. "القوايم والتحديثات": شغّل "هات القايمة المصرية دلوقتي".
7. افتح "سجل العمليات".

بعد العرض، دوس "ابدأ الديمو من الأول".

لو فتحت الديمو بعد أكتر من يومين، هتلاقي تنبيه إن القوايم قديمة. ده مقصود. حدّثها، أو ابدأ الديمو من الأول.

## Tests

`python -m pytest -v` runs every acceptance test. It takes several minutes because each test starts from a fresh system.
