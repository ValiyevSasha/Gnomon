# Gnomon — Binalarda Enerji İsrafının Hibrid ML + LLM Analitikası

**Gnomon** saatlıq elektrik sayğacı datasından binanın "normal" enerji davranışını öyrənir, normadan kənar istehlakı gün və saat dəqiqliyi ilə tapır, onu kVt·saat, AZN, təbii qaz və CO2 ilə ölçür və hər tapıntını real ölçmələrə əsaslanan sübutla təqdim edir. Maşın öyrənməsi (ML) qatı hesablayır, böyük dil modeli (LLM) qatı nəticəni mühəndis dilində izah edir; LLM-in yazdığı hər rəqəm hesablanmış faktlarla avtomatik təsdiqlənir.

| Real nəticə: A binası, Bakı, 2025 (v3 dataset, 8 760 saatlıq real ölçmə) | |
|---|---|
| Bina | İnzibati bina, 27 900 m², 2 400 işçi, illik **1 988 290 kVt·saat** |
| Aşkarlanan israf dövrləri | **21 tapıntı** |
| Ölçülən artıq istehlak | **49 819 kVt·saat** (illik istehlakın 2,51%-i) |
| 70% aradan qaldırılma | **34 873 kVt·saat · 4 359 AZN · 7 011 m³ təbii qaz · 13,3 t CO2** |
| Görülməmiş data üzrə model dəqiqliyi | **MAE 21,76 kVt·saat**, sadə bazadan **33,0% dəqiq** (təmiz saatlarda R² 0,981) |

### Ən böyük tapıntılar (A binası, 2025, ən son analiz)

| Dövr | Günün hissəsi | Artıq, kVt·saat | Ehtimal olunan səbəb |
|---|---|---|---|
| 04.01 – 28.12 | qeyri-iş günü | **12 741** | BMS həftəsonu qrafiki: boş binada ventilyasiya və işıq şənbə-bazar 08:00–18:00 işləyir (93 gün, +13,7 kVt) |
| 05.08 – 12.08 | iş saatları | **5 120** | İsti dalğasında çiller/VRF səmərəliliyinin düşməsi və ya setpointin həddən aşağı salınması (+11,1%) |
| 19.08 – 28.08 | iş saatları | **4 880** | Soyutmanın artıq işləməsi: setpoint və ya qrafik səhvi (+9,6%) |
| 23.06 – 07.07 | bütün gün | **4 480** | Soyutma avadanlığı 24/7 rejimdə qalıb, gecə və həftəsonu söndürülməyib (+12,5 kVt) |
| 17.10 – 24.10 | iş saatları | **4 410** | Keçid mövsümündə isitmə və soyutma eyni vaxtda işləyir (+15,5%) |
| 25.06 – 03.07 | iş saatları | **4 130** | Çiller/VRF iş saatlarında artıq yüklənib (+15%) |
| 29.09 – 03.10 | iş saatları | **3 320** | Keçid mövsümündə (16–18 °C) isitmə və soyutma eyni vaxtda işləyir (+14%) |
| 12.09 – 21.09 | bütün gün | **2 330** | 24/7 işləyən avadanlıq keçid mövsümündə söndürülməyib |
| 28.07 – 08.08 | axşam | **1 530** | Soyutma/AHU qrafiki 18:00-dan sonra uzadılıb |
| 13.12 – 31.12 | qeyri-iş günü | **1 280** | Həftəsonları isitmə aşağı rejimə keçirilməyib |
| digər 11 tapıntı | iş saatları, qeyri-iş günü, gecə | **5 598** | Bayram günləri BMS təqvimində yoxdur, şənbə iş günlərində bütün bina açılıb, gecə rejimi söndürülməyib |

İsrafın günün hissələri üzrə bölgüsü: iş saatları 24 053, qeyri-iş günü 16 446, bütün gün 6 810, axşam 1 530, gecə 980 kVt·saat. Hər tapıntı real ölçmələrlə sübut olunur; şaxtalı günlər, insanla izah olunan şənbələr, bayramlar və axşam tədbirləri israf sayılmır. Tam cədvəl: [`tapintilar_A_binasi.xlsx`](tapintilar_A_binasi.xlsx), [`tapintilar_A_binasi.csv`](tapintilar_A_binasi.csv).

---

## Niyə Gnomon fərqlidir

| İnnovasiya | Nə verir |
|---|---|
| **48 rejimli fizika-məlumatlı model** | Hər "gün tipi × saat" cütü üçün ayrıca model; temperatur asılılığı istilik, keçid və soyutma zonalarında parça-xətti spline ilə öyrənilir |
| **Özünü təmizləyən baza** | Anomal günlər iterativ olaraq təlimdən çıxarılır, israf heç vaxt "normal" kimi öyrənilmir |
| **Bloka davamlı səs-küy qiyməti** | σ ardıcıl günlərin fərqlərindən hesablanır; uzun israf dövrləri hədləri şişirtmir |
| **Statistik əhəmiyyət süzgəci** | Dövr yalnız cəmi artıqlıq $3\sigma\sqrt{n}$ həddini keçəndə tapıntı olur |
| **Miqyasdan asılı olmayan aşkarlama** | 30 dəfə kiçik və 3 dəfə böyük binada eyni tapıntılar və eyni israf faizi |
| **Əks-faktual sübut** | Hər tapıntı eyni temperatur və doluluqdakı real "oxşar normal gün" ilə müqayisə olunur |
| **Erkən xəbərdarlıq** | İsrafın ikinci günündə siqnal; qarşısı alına bilən enerji ayrıca ölçülür |
| **Fakt-təsdiqli LLM** | Dil modeli yalnız hesablanmış faktlarla işləyir; hər rəqəm avtomatik yoxlanır |
| **Fiziki vahidlərə çevirmə** | kVt·saat → AZN, m³ təbii qaz və ton CO2, rəsmi milli və beynəlxalq əmsallarla |

---

## Elmi əsaslar

Gnomon enerji səmərəliliyi ölçmə və yoxlama (M&V) sahəsinin qəbul olunmuş prinsiplərinə əsaslanır:

- **ASHRAE Guideline 14 və IPMVP (Option C)** — bütöv bina səviyyəsində regressiya əsaslı enerji bazası və "faktiki − gözlənilən" qənaət hesabı.
- **Dəyişmə-nöqtəli (change-point) temperatur modelləri** — ASHRAE tərs modelləşdirmə yanaşması; Gnomon bunu çoxdüyünlü spline ilə ümumiləşdirir.
- **Huber robust reqressiyası** (Huber, 1964) — kənar dəyərlərə davamlı parametr qiymətləndirməsi.
- **Median mütləq sapma (MAD)** (Hampel, 1974) — $1{,}4826$ uyğunluq sabiti ilə normal paylanmaya kalibrlənmiş robust səs-küy qiyməti.
- **Mərkəzi limit teoremi** — $n$ günlük səs-küy cəminin $\sigma\sqrt{n}$ ilə böyüməsi; əhəmiyyət həddinin əsası.
- **IPCC 2006** və **Azərenerji (2025)** — təbii qazın emissiya əmsalı və İES-in xüsusi yanacaq sərfi.

---

## İş axını

```
Saatlıq dataset (Excel / CSV)
        │
        ▼
1. Ağıllı yükləyici
   ├─ başlıq sətri, ayırıcı (; , tab |), kodlaşdırma və onluq vergül avtomatik tanınır
   ├─ tarix, saat (0–23 və 1–24), gün tipi və insan sayı normallaşdırılır
   └─ data auditi: boş, təkrar və çatışmayan saatlar şəffaf hesablanır
        │
        ▼
2. ML qatı — normal yük modeli
   ├─ 48 robust reqressiya (gün tipi × saat)
   ├─ iterativ özünü təmizləmə
   ├─ robust σ, dövr aşkarlama, statistik əhəmiyyət
   ├─ boş bina qaydası, erkən xəbərdarlıq, oxşar gün sübutu
   └─ zamana görə kənar-nümunə validasiyası
        │   (hesablanmış faktlar, JSON)
        ▼
3. LLM qatı — izah və sual-cavab
   ├─ mühəndis hesabatı və Sİ Söhbət
   └─ rəqəm təsdiq qapısı: hər ədəd faktlarla tutuşdurulur
        │
        ▼
4. Qərar və hesabat
   ├─ prioritetləşdirilmiş tapıntılar və tədbir planı
   ├─ AZN, təbii qaz və CO2 ekvivalenti
   └─ A4 PDF və Excel icmalı
```

---

## Riyazi model

### 1. Data və günün hissələri

Hər ölçmə $t$ üçün: istehlak $y_t$ (kVt·saat), xarici temperatur $T_t$ (°C), insan sayı $P_t$, gün tipi $w_t$ və saat $h_t \in \{0,\dots,23\}$. Saatlar beş funksional hissəyə bölünür:

| Hissə | Saatlar |
|---|---|
| gecə | 23:00–04:59 (iş günü) |
| səhər tezdən | 05:00–07:59 (iş günü) |
| iş saatları | 08:00–17:59 (iş günü) |
| axşam | 18:00–22:59 (iş günü) |
| qeyri-iş günü | bütün 24 saat |

### 2. Fizika-məlumatlı əlamətlər

İstehlakın temperaturdan asılılığı isitmə, keçid və soyutma zonalarında fərqli meyillidir. Bu asılılıq hinge funksiyaları ilə tutulur:

$$
x_t = \Big[\,T_t,\ (T_t - k_1)_+,\ \dots,\ (T_t - k_9)_+,\ \tfrac{P_t}{1000}\,\Big],\qquad (u)_+ = \max(0, u)
$$

$$
k \in \{0, 4, 8, 12, 16, 20, 24, 28, 32\}\ ^\circ\mathrm{C}
$$

### 3. Robust normal yük modeli

Data 48 rejimə bölünür, $g = (w, h)$, və hər rejim üçün ayrıca model qurulur:

$$
\hat y_t = \max\!\Big(0,\ s_g \cdot \big(\beta_{0,g} + \beta_g^{\top} x_t\big)\Big),\qquad s_g = \frac{\operatorname{median}|y|}{100}
$$

$s_g$ miqyas normallaşdırmasıdır: model binanın ölçüsündən asılı olmadan eyni dəqiqliklə işləyir. Parametrlər Huber itkisi ilə tapılır:

$$
\min_{\beta,\,\sigma}\ \sum_{t \in g} \Big[\sigma + H_\varepsilon\!\Big(\frac{y_t/s_g - \beta_0 - \beta^{\top}x_t}{\sigma}\Big)\sigma\Big] + \alpha\lVert\beta\rVert_2^2
$$

$$
H_\varepsilon(r) = \begin{cases} r^2, & |r| \le \varepsilon \\ 2\varepsilon|r| - \varepsilon^2, & |r| > \varepsilon \end{cases},\qquad \varepsilon = 1{,}35,\ \ \alpha = 10^{-3}
$$

Kiçik qalıqlarda itki kvadratik, böyük qalıqlarda xəttidir: model normal davranışı dəqiq öyrənir, sıçrayışlar onu əymir.

### 4. Artıq istehlak və özünü təmizləmə

$$
e_t = y_t - \hat y_t,\qquad E_{d,p} = \sum_{t \in (d,\,p)} e_t
$$

Ən çox 6 iterasiya ərzində $E_{d,p} > c_p + (\kappa + 0{,}5)\,\sigma_p$ şərtini ödəyən gün-hissə cütləri təlimdən çıxarılır və model yenidən qurulur ($c_p$ — təmiz günlərin medianı, $\kappa$ — həssaslıq, standart $2{,}0$). Nəticədə baza yalnız həqiqətən normal günlərdən öyrənilir.

### 5. Bloka davamlı səs-küy qiyməti

$$
\Delta_d = E_{d,p} - E_{d-1,p},\qquad
\sigma_p = \frac{1{,}4826 \cdot \operatorname{median}\big|\Delta - \operatorname{median}(\Delta)\big|}{\sqrt{2}}
$$

Fərqlər səviyyə sürüşmələrini aradan qaldırır, MAD isə kənar dəyərləri; $\sqrt{2}$ iki müstəqil günün fərqinin dispersiyasını kompensasiya edir.

### 6. Dövr aşkarlama və statistik əhəmiyyət

Gün işarələnir, əgər $E_{d,p} > c_p + \kappa\,\sigma_p$. Ardıcıl işarələnmiş günlər dövrə birləşir; qısa boşluq yalnız $E > c_p + \sigma_p$ olduqda körpü sayılır. $n$ günlük dövr $D$ tapıntı olur, əgər:

$$
\sum_{d \in D} E_{d,p} \ \ge\ 3\,\sigma_p\sqrt{n}
\qquad\text{və}\qquad
\sum_{d \in D} E_{d,p} \ \ge\ 0{,}06 \cdot \overline{Y}_{\text{gün}}
$$

Birinci şərt nəticənin təsadüfi səs-küy olmadığını (3σ), ikincisi isə əməli əhəmiyyətini təmin edir; hədd orta gündəlik istehlaka $\overline{Y}_{\text{gün}}$ bağlıdır və hər binaya avtomatik uyğunlaşır. Qısa, lakin çox güclü hadisələr $\max E > c_p + 5\sigma_p$ qaydası ilə ayrıca tutulur.

$$
\text{artım} = \frac{\sum E}{\sum \hat y}\cdot 100\%,\qquad
\text{etibar} = \begin{cases}
\text{yüksək}, & n_{\text{anomal}} \ge 3,\ \text{artım} \ge 10\% \\
\text{orta}, & n_{\text{anomal}} \ge 2 \\
\text{aşağı}, & \text{əks halda}
\end{cases}
$$

### 7. Erkən xəbərdarlıq və önlənən enerji

Siqnal dövrün ikinci anomal günündə verilir. Bu andan sonra qarşısı alına bilən enerji:

$$
E_{\text{önlənən}} = \sum_{d > d_{\text{siqnal}}} \max(0, E_{d,p})
$$

### 8. Əks-faktual sübut: oxşar normal gün

$$
d^{*} = \arg\min_{d \in \text{normal}}\ \Big( |T_d - T_0| + \frac{|P_d - P_0|}{\max(\operatorname{std}(P),\,1)} \Big)
$$

Tapıntının ən güclü günü eyni şəraitdəki real normal günlə yan-yana göstərilir: fərq yalnız davranışdan qaynaqlanır.

### 9. Boş bina qaydası

Qeyri-iş günündə bina boşdur və yükü eyni temperaturda iş günü gecəsinin yükünə bərabər olmalıdır. İş günü gecələri üzərində outlier-təmizləməli Huber modeli $\hat y^{\text{boş}}(T)$ qurulur. Qeyri-iş günlərinin ən azı 70%-də $y > \hat y^{\text{boş}}$ olduqda və cəm $3\sigma\sqrt{N}$ həddini keçdikdə təkrarlanan israf aşkarlanır.

### 10. Validasiya və mühəndis göstəriciləri

Model tarixlərin ilk 80%-i ilə öyrədilir və heç görmədiyi son 20%-də sınanır:

$$
\mathrm{MAE} = \frac{1}{N}\sum_{t \in \text{sınaq}} |y_t - \hat y_t|,\qquad
\text{qazanc} = 1 - \frac{\mathrm{MAE}_{\text{model}}}{\mathrm{MAE}_{\text{median}}} = 1 - \frac{21{,}76}{32{,}48} = 33{,}0\%
$$

$$
\mathrm{LF} = \frac{\bar y}{y_{\max}}\cdot 100\%,\qquad R^2 = 1 - \frac{\sum (y - \hat y)^2}{\sum (y - \bar y)^2}
$$

### 11. Qənaət, təbii qaz və CO2

$$
Q_{\text{kVt·saat}} = r \sum E,\qquad Q_{\text{AZN}} = \tau \cdot Q_{\text{kVt·saat}},\qquad r \in \{0{,}5;\ 0{,}7;\ 0{,}9\},\ \ \tau = 0{,}125\ \text{AZN/kVt·saat}
$$

$$
g = \frac{232\ \text{q ş.y./kVt·saat}}{1154\ \text{q ş.y./m}^3} = 0{,}20104\ \frac{\text{m}^3}{\text{kVt·saat}},\qquad
c = g \cdot 0{,}03382\ \frac{\text{GJ}}{\text{m}^3} \cdot 56{,}1\ \frac{\text{kq CO}_2}{\text{GJ}} = 0{,}38143\ \frac{\text{kq CO}_2}{\text{kVt·saat}}
$$

Hər qənaət edilən kVt·saat elektrik stansiyasında yandırılmayan təbii qaz və atmosferə buraxılmayan CO2 deməkdir.

### 12. Fakt-təsdiqli LLM

LLM-ə yalnız hesablanmış faktlar verilir: audit, tapıntılar, qənaət ssenariləri və sualın hesablanmış cavabı. Cavabdakı hər ədəd $x$ faktlar çoxluğu $K$ ilə yoxlanır:

$$
x \text{ qəbul edilir} \iff \exists\, k \in K:\ |x - k| \le \max\big(0{,}05,\ 0{,}005\,|k|\big)
$$

Təsdiqlənməyən mətn istifadəçiyə çatmır; onun yerinə eyni faktlardan deterministik qurulmuş cavab göstərilir. Beləliklə dil modelinin təbiiliyi ilə hesablama sisteminin dəqiqliyi birləşir.

---

## Doğrulama

### Gizli israf sınağı

Nümunədən tamamilə fərqli bina üzərində sınaq: tədris binası, 6 200 m², 2024-cü il (8 784 saat), 7 dəfə kiçik yük, −13,6…33 °C, 6 günlük iş həftəsi, tətillər və bayramlar. Dataya həcmi əvvəlcədən bilinən israflar və israf olmayan tələlər (kəskin şaxta, bayramlar) yerləşdirilib.

| Yerləşdirilmiş israf | Tapılan / real | Etibar | Siqnal |
|---|---|---|---|
| Qış tətilində qızdırıcılar | 2 773 / 2 775 kVt·saat (**99,9%**) | yüksək | 1 gün |
| İş günləri gecə işıq və ventilyasiya | 1 183 / 1 188 (**99,6%**) | yüksək | 1 gün |
| Yay tətilində kondisionerlər | 3 494 / 3 511 (**99,5%**) | yüksək | 1 gün |
| Dərs saatlarında +9% incə artım | 534 / 551 (**96,9%**) | orta | 1 gün |
| Tək günlük +50% sıçrayış | tapıldı | aşağı | eyni gün |

Şaxta və bayramlar israf sayılmadı: **0 yanlış tapıntı**. Erkən siqnalla artıq istehlakın **79%-i** önlənə bilərdi.

### Generalizasiya

| Ssenari | Nəticə |
|---|---|
| Bina 30 dəfə kiçik / 3 dəfə böyük | Eyni tapıntılar, eyni israf faizi |
| Nöqtəli vergüllü CSV, onluq vergül, `cp1254` kodlaşdırma | Avtomatik tanınır |
| 1–24 saat formatı, gün tipi sütunu olmayan data | Avtomatik tanınır |
| Boş və ya qismən boş insan sayı sütunu | Model avtomatik uyğunlaşır |
| Uzun il, 6 günlük iş həftəsi, başqa iqlim | Tam analiz |

**35 avtomatik test** — analiz dəqiqliyi, söhbətin rəqəm dəqiqliyi, LLM təsdiq qapısının səhv rəqəmləri bloklaması, PDF və Excel ixracları, yükləmə və tarixçə.

---

## İnterfeys

| Bölmə | Məzmun |
|---|---|
| İcmal | KPI-lar, prioritet tapıntı və oxşar gün sübutu, 365×24 yük xəritəsi, CO2 və qaz ekvivalenti |
| Bina 3D | İnteraktiv 3D bina modeli, DXF/JSON çertyoj oxuyucu, otaq telemetriyası |
| Tarixi monitor | İlin gün-gün simulyasiyası, saatlıq büdcə, xəbərdarlıq jurnalı |
| Tapıntılar | Problem → Sübut → Həll → Qənaət, oxşar gün qrafikləri |
| Analitika | Kənar-nümunə validasiyası, mühəndis KPI-ları, temperatur əyrisi |
| Fəsil və avadanlıq | Temperatura görə fəsillər, avadanlıq payları, boş bina norması |
| Sİ Söhbət | Bütün dataset üzrə təbii dildə sual-cavab, audit statistikası |
| Qənaət | Tarif kalkulyatoru, 50/70/90% ssenarilər, qaz və CO2 |
| Hesabat | LLM mühəndis hesabatı və rəqəm təsdiqi |
| Tarixçə | Aparılmış analizlər; bir kliklə istənilən analizə qayıdış |
| Data və ayarlar | Fayl yükləmə, keyfiyyət yoxlaması, həssaslıq parametrləri |

İxraclar: Tapıntılar (`.xlsx`, `.csv`), Ümumi icmal (A4 `.pdf`, `.xlsx`).

---

## İşə salma

```bash
pip install -r requirements.txt
python -m uvicorn server:app --port 8000
```

Brauzerdə `http://localhost:8000` açın; sayt ən son aparılmış analizi avtomatik açır (hələ analiz yoxdursa, nümunə data göstərilir). Əvvəlki analizlər "Tarixçə" bölməsindədir.

```bash
python cli.py Dataset_2025_ENERGY_AI_HACKATHON_v3.xlsx -o tapintilar.xlsx --csv tapintilar.csv
python -m pytest tests -v
```

## Fayl strukturu

| Fayl | Təyinat |
|---|---|
| `engine.py` | Ağıllı yükləyici, ML modeli, aşkarlama, validasiya, qənaət, qaz və CO2 |
| `ai_explain.py` | LLM qatı, fakt paketi, rəqəm təsdiq qapısı |
| `chat_engine.py` | Bütün dataset üzrə sual-cavab mühərriki |
| `server.py` | FastAPI server, analiz keşi, tarixçə, təhlükəsizlik başlıqları |
| `report_export.py` | PDF və Excel hesabatları |
| `building.py` | 3D bina modeli və çertyoj oxuyucu |
| `cli.py` | Komanda sətri interfeysi |
| `static/` | Veb interfeys |
| `tests/` | Avtomatik testlər |
| `data/` | Nümunə dataset və avadanlıq cədvəli |
