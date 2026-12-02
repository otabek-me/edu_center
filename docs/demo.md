# EduCenter - Demo Ma'lumotlar Flaski (docs/demo.md)

- **Dataset:** `it_center`
- **Maqsad:** IT o'quv markazi uchun tayyor, demo boshqaruv tizimi.

## 1. Tizim interfeysi (CLI)

- `python manage.py seed_demo --dataset it_center`
- `--dry-run` — bajarishdan oldin summalar chiqaradi, hech qanday saqlash qilmaydi.
- `--seed` — asl bajarish (mavjud maydonlar uchun idempotent).

## 2. Kuralar

- **Idempotent:** keyinki `created / existing / updated / skipped` hisobi to'g'ri bo'ladi.
- **Haqiqiy yozuvlar o'zgarmaydi** (demo xos identifikatorlar bilan).
- **Biznes validatsiyalardan chiqmaydi** — `seed_demo` faqat biznes to'g'riligi uchun `clean()`/validatorlarni ishlatadi.
- **Tashqi ta'sir yo'q:** SMS, email, payment, webhook yuborilmaydi.
- **Parollar:** hardhack qilinmaydi, avtomatik generatsiya, eksistentsiyalarga saqlanadi.
- **Ishga tushmaydi:** avtomatik startup Yoki GET so'rovida ishlamaydi.
- **Audit manbai:** `demo_seed` aniqlanadi (real foydalanuvchi hodisalari ajratiladi).

## 3. Dataset

### Kurslar (8 ta)
| Nom | Davomiylik | Narx |
|---|---|---|
| Kompyuter savodxonligi | 2 oy | 450 000 so'm oy |
| Frontend dasturlash | 6 oy | 900 000 so'm oy |
| Python Backend | 6 oy | 1 000 000 so'm oy |
| Full Stack dasturlash | 10 oy | 1 300 000 so'm oy |
| UI/UX dizayn | 4 oy | 850 000 so'm oy |
| Flutter mobil dasturlash | 6 oy | 1 000 000 so'm oy |
| Data Analytics | 5 oy | 1 100 000 so'm oy |
| Bolalar uchun dasturlash | 4 oy | 600 000 so'm oy |

- Narx: oyiga (monthly). Pulling birligi: UZS.

### O'quvchilar - 40 ta
- 1 demo SUPERADMIN, 2 demo ADMIN, 40 demo STUDENT.
- Haqiqiy userlar o'zgarmaydi.

### O'qituvchilar - 8 ta (ishlogi demo shaxslar)
- Aziz Karimov (Frontend), Madina Rasulova (Python Backend), Sardor Olimov (Full Stack), Nilufar Ergasheva (UI/UX), Bekzod Tursunov (Flutter), Shahnoza Qodirova (Data Analytics), Dilshod Rahimov (Kompyuter savodxonligi), Mohira Ismoilova (Bolalar uchun dasturlash).
- Haqiqiy bio/rasm/kontakt ishlatilmaydi.

### Guruhlar - 10 ta
- CS-01, FE-01, FE-02 (yangilangan bo'sh), PY-01, PY-02 (rejalashtirilgan bo'sh), FS-01, UX-01, FL-01, DA-01, KD-01.
- 8 ga 5 nafad = 40 o'quvchi (FE-02 bo'sh, PY-02 rejalashtirilgan bo'sh).

### Testlar - 8 ta, har birida 10 savol
1. Kompyuter savodxonligi - kirish testi
2. HTML va CSS asoslari
3. JavaScript asoslari
4. Python asoslari
5. Django va HTTP asoslari
6. SQL asoslari
7. UI/UX asoslari
8. Algoritmik fikrlash

- Status: 5 published, 2 draft, 1 review.

### Natijalar
- 30 dan ortiq yakunlangan urinish.
- Haqiqiy vaqt oynasi active attempt.
- Ball javoblardan hisoblanadi (tasodifiy ball emas).
- Tugagan urinish javoblari saqlanmaydi.
- Boshqa student attemptiga kirish mumkin emas.

### Musobaqalar - 3 ta
- Frontend Challenge (yakunlangan), Python Battle (faol), IT Bilimdon (kelajak).
- Vaqtlar joriy sanaga nisbatan.

### Bildirishnomalar, media, kontaktlar, demo parollar, import workflow
- Bildirishnomalar: 20-30 kraqi xabar, guruh/test/natija/musobaqa/jadval, read/unread.
- Media: lokal placeholder yoki yangi yaratilgan rasm (yok bo'lsa ham ishlashi kerak).
- Kontaktlar: example.com email, sintetik telefon, tashqi SMS no-op.
- Parollar: hardcode qilinmaydi, local/avtomatik generatsiya.

## 4. Keyingi tomonlar (demo hisob va xavfsiz kirish)

- Kirish tartibi: demo SUPERADMIN -> ADMINlar -> o'quvchilar.
- Xavfsizlik: token/parol/OTP chiqmaydi; shablon resurslari static/demo.

## 5. Natija vazifasi

- `Created / Existing / Updated / Skipped` sonlarini chiqarish.
- Birinchi ishda dublikat yaratmang.
- Bo'sh qolgan modullarni aniqlab chiqarish (olib tashlanish emas!).
- `seed_demo` ildizida qolgan haqiqiy xatolar.
