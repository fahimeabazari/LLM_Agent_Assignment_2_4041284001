# تمرین دوم LLM Agents — داستان‌ساز اختصاصی کودک با سه عامل AutoGen

یک سامانهٔ چندعاملی با **Microsoft AutoGen AgentChat** که با گرفتن مشخصات یک کودک، داستانی اختصاصی، منسجم، ایمن و متناسب با سن او به فارسی می‌سازد. مدل زبانی از طریق **AvalAI** صدا زده می‌شود. سه عامل در این سامانه همکاری می‌کنند:

| عامل | نقش |
|---|---|
| **Author** (نویسنده) | تحلیل ورودی، برنامه‌ریزی داستان، نوشتن پیش‌نویس و اصلاح آن بر اساس بازخورد |
| **Editor** (ویراستار) | نمره‌دهی با ۷ معیار وزن‌دار، فهرست ایرادهای بحرانی، بازخورد دقیق و قابل اجرا، و بررسی نهایی نسخهٔ داستان‌گو |
| **Storyteller** (داستان‌گو) | بازنویسی نسخهٔ تأییدشده برای بلندخوانی، بدون تغییر خط داستان |

جزئیات معماری در [`report.md`](report.md) آمده است.

## اجرای سریع

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export AVALAI_API_KEY="your_api_key_here"   # Windows: set AVALAI_API_KEY=your_api_key_here
python main.py --input input.json --output output.json
```

به Python نسخهٔ ۳.۱۰ یا بالاتر نیاز است.

## متغیرهای محیطی

| متغیر | الزامی؟ | پیش‌فرض | توضیح |
|---|---|---|---|
| `AVALAI_API_KEY` | ✅ | — | کلید API سرویس AvalAI |
| `AVALAI_BASE_URL` | ❌ | `https://api.avalai.ir/v1` | آدرس API سازگار با OpenAI |
| `AVALAI_MODEL` | ❌ | `gpt-4o-mini` | نام مدل (هر مدل مجاز در AvalAI) |
| `MAX_REVISIONS` | ❌ | `2` | سقف دورهای اصلاح نویسنده (حداکثر ۲) |
| `MAX_STORYTELLER_REVISIONS` | ❌ | `1` | سقف اصلاح نسخهٔ داستان‌گو |
| `AUTHOR_TEMPERATURE` / `EDITOR_TEMPERATURE` / `STORYTELLER_TEMPERATURE` | ❌ | `0.85` / `0.2` / `0.7` | دمای هر عامل |

به‌جای export کردن متغیرها، می‌توانید فایل `.env.example` را به `.env` کپی کنید و کلید را در آن بگذارید. برنامه این فایل را خودش می‌خواند. فایل `.env` در `.gitignore` است و کلید هرگز در مخزن قرار نمی‌گیرد.

## گزینه‌های خط فرمان

```bash
python main.py --input input.json --output output.json            # اجرای عادی
python main.py --input input.json --output output.json --debug    # نمایش کامل گفت‌وگوی عامل‌ها در کنسول
python main.py --input input.json --output output.json --mock     # تست آفلاین بدون کلید (پاسخ‌های ساختگی)
python run_examples.py                                            # اجرای همهٔ ورودی‌های examples/inputs
python -m unittest discover -s tests -v                           # ۲۱ آزمون خودکار، بدون کلید و بدون مصرف اعتبار
```

## قرارداد ورودی و خروجی

ورودی مطابق نمونهٔ صورت تمرین است (`input.json`). خروجی دقیقاً این کلیدها را دارد:

```json
{ "story_id": "...", "title": "...", "story": "...", "moral": "...", "age_range": "6-8" }
```

برنامه برای ورودی‌های متنوع هم مقاوم است:
- طول داستان را به هر یک از این شکل‌ها می‌پذیرد: عدد (`450`)، بازه (`"400-500"`)، یا متن فارسی (`"۲۰۰ تا ۲۵۰ کلمه"`).
- کلیدهای اضافه، مثل `tone` یا `constraint`، به‌عنوان «الزام اضافه» به عامل‌ها منتقل می‌شوند.
- فیلدهای حساس، مثل نام خانوادگی، نشانی، تلفن و نام مدرسه، **دور ریخته می‌شوند** و در هیچ پرامپت یا لاگی ذخیره نمی‌شوند.

## ساختار پروژه

```
main.py               نقطهٔ ورود (CLI)
run_examples.py       اجرای دسته‌ای نمونه‌ها
agents/               تعریف سه عامل: author.py, editor.py, storyteller.py (+ base.py)
prompts/              System Message هر عامل: author.md, editor.md, storyteller.md
core/
  orchestrator.py     هماهنگ‌کنندهٔ گردش کار، چرخهٔ اصلاح و انتخاب بهترین نسخه
  request.py          نرمال‌سازی ورودی، حریم خصوصی، Brief مشترک و قواعد سنی
  checks.py           بررسی‌های قطعی کد (تعداد کلمات، نام کودک، موارد ممنوع)
  parsing.py          استخراج مقاوم خروجی عامل‌ها (تگ‌ها و JSON)
  transcript.py       لاگ کامل تعامل (.log و .json)
  config.py           تنظیمات، .env و ساخت Model Client برای AvalAI
  mock.py             کلاینت ساختگی برای تست آفلاین
examples/inputs/      ۱۰ ورودی عمومی تمرین
examples/outputs/     خروجی‌های تولیدشده (نسخهٔ نهایی)
examples/outputs_v1_baseline/, outputs_v2/, outputs_v3/  خروجی‌های نسخه‌های قبلی، برای مقایسه (report.md بخش ۷)
logs/                 لاگ تعامل عامل‌ها (هر اجرا یک .log و یک transcript.json)
logs/v1_baseline/, logs/v2/, logs/v3/  لاگ‌های نسخه‌های قبلی
tests/                آزمون‌های خودکار (unittest)
report.md             گزارش معماری و تحلیل
```
