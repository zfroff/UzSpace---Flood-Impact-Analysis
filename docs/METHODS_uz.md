# Sardoba toʻgʻoni yorilishi: ehtimoliy yangi suv bosish va xavf ostidagi obyektlar (qisqacha)

Usul va barcha raqamlarning toʻliq tavsifi: [METHODS.md](METHODS.md) (ingliz tilida).

## Hodisa va maʼlumotlar

Sardoba suv omborining toʻgʻoni (Sirdaryo viloyati) **2020-yil 1-mayda** yorilgan. Biz Sentinel-1A radarining ikki
suratini solishtiramiz (IW GRD, gamma0 RTC, dB, VV va VH qutblanishlari, 151-orbita, pasayuvchi): **hodisadan oldin —
2020-yil 23-aprel**, **hodisadan keyin — 2020-yil 5-may**. Yordamchi qatlamlar: doimiy suv niqobi (JRC GSW va ESA
WorldCover), WorldCover 2020 ekin maydonlari niqobi, OpenStreetMap yoʻllari. Barcha maydon va uzunliklar pilot hudud
chegarasi ichida (87 612 ga), 10 m toʻrda, **EPSG:32642** proyeksiyasida hisoblanadi.

## Usul

1. Spekl shovqinini kamaytirish uchun **Lee 5×5** filtri (chiziqli quvvatda).
2. Yangi suv — faqat qaytgan signalning **kamayishi**: **ΔVV < −3 dB**, **keyingi VV < −15 dB**, **ΔVH < −1 dB**.
   Silliq suv yuzasi radar signalini chetga qaytaradi, shuning uchun surat qorayadi. Mutlaq farq ishlatilmaydi: u suv
   omborining qurigan qirgʻoqlarini va oʻsayotgan ekinlarni ham hisobga olib qoʻygan boʻlardi.
3. Doimiy suv piksellari (`permanent_water_mask == 1`) chiqarib tashlanadi. Shu sababli suv omborining sayozlashishi
   hech qachon yangi suv bosish deb hisoblanmaydi.
4. **20 pikseldan (0,2 ga)** kichik dogʻlar olib tashlanadi.

**Chegaraviy qiymatlar qanday tanlangan.** Faqat 10 ta ishlab chiqish nuqtasi (dev points) va belgilanmagan surat
statistikasi boʻyicha; 36 ta tekshiruv nuqtasi sozlashda umuman ochilmagan. −15 dB avtomatik baholarga yaqin
(Kittler–Illingworth −14,55 dB, Gauss aralashmasi −14,38 dB); doimiy suvning medianasi −17,4 dB. 3 dB ga pasayish
quvvatning ikki baravar kamayishini bildiradi; −3,5 dB da DEV-01 nuqtasi yoʻqoladi. VH sharti 291 ga (2,8 %) ni olib
tashlaydi va birorta dev nuqtani oʻzgartirmaydi. Filtrsiz 25 597 ta dogʻ hosil boʻladi, ularning aksariyati shovqin.

## Natijalar

| Koʻrsatkich | Qiymat |
|---|---:|
| Ehtimoliy yangi suv bosish | **10 230 ga** (ishonch darajasi boʻyicha oraliq 5 085–11 827 ga) |
| Xavf ostidagi ekin maydonlari | **5 307 ga** (suv bosgan hududning 52 %) |
| Suv ostidagi avtomobil yoʻllari | **32,3 km** (taxminiy) |
| Barcha yoʻllar, dala yoʻllari bilan | **75,8 km** (taxminiy) |
| Suv bosgan hududdagi aholi (GHSL / WorldPop) | **512 / 1 715** kishi (taxminiy, quyi baho) |
| Ustuvor joylar | **15** |

Asosiy suv massivi (7 445 ga, 73 %) shimoli-sharqdagi tekislikda joylashgan. A373a trassasi (Toshkent–Jizzax, taxminan
1,9 km) va D045 yoʻli (taxminan 1,0 km) qismlari suv ostida qolgan.

## Tekshiruv

36 ta tekshiruv nuqtasi boʻyicha (etalon — Sentinel-2, 19-aprel va 4-may): **10** ta toʻgʻri aniqlangan suv bosish,
**0** ta notoʻgʻri signal, **4** ta oʻtkazib yuborilgan, **14** ta toʻgʻri aniqlangan quruq joy, **8** ta noaniq holat.
**36 ta nuqta — bu tanlab tekshirish, butun hudud boʻyicha aniqlik emas.** Shuning uchun butun xaritani Sentinel-2
bilan solishtirdik: radar aniqlagan suvning **94 %** i yangi suv sifatida tasdiqlanadi, IoU **0,64** (asosiy massivda
**0,85**). Asosiy massivdan tashqarida radar sayoz suvning bir qismini koʻrmaydi, shuning uchun yakuniy raqamlar
haqiqiydan kamroq boʻlishi ehtimoli yuqori. Copernicus EMS Global Flood Monitoring (GFM) xaritasi bilan (5-maydagi
oʻsha Sentinel-1A oʻtishi) solishtirganda: GFM suv bosgan hududining **94 %** ini biz ham aniqlaymiz, IoU **0,67**.
Ikkala solishtirish ham chegaraviy qiymatlar qotirilgandan keyin bajarilgan va sozlashga taʼsir qilmagan.

## Suvning chekinishi (faqat hisobot uchun)

Oʻsha qotirilgan chegaraviy qiymatlar xuddi shu orbitadagi (151, pasayuvchi) keyingi Sentinel-1A oʻtishlariga, har
doim 23-aprel suratiga nisbatan qoʻllandi; hech narsa sozlanmadi. Suv bosgan maydon: 5-may (+4 kun) **10 230 ga**,
17-may (+16 kun) **2 543 ga**, 29-may (+28 kun) **1 128 ga**. **Nazorat** — 11 → 23-aprel jufti, ikkala surat ham
yorilishdan oldin: qoida **105 ga** topadi (5-may maydonining taxminan 1 %) — bu sugʻorish va nam tuproqdan
keladigan soxta signallar darajasi. Toʻxtovsiz suv ostida qolgan ekin maydoni: 5-maydan keyin kamida 12 kun
**1 103 ga**, kamida 24 kun **264 ga**. Cheklovlar: bazaviy surat bitta (23-aprel), shuning uchun kech sanalarda ekin
oʻsishi va sugʻorish taʼsiri kuchliroq; faqat Sentinel-1A, 12 kunda bir marta (bu orbitada Sentinel-1B yoʻq).
Batafsil: METHODS.md, §5e.

## Asosiy cheklovlar

- Radar surati **yorilishdan 4 kun keyin** olingan: xarita eng yuqori suv bosishni emas, 5-maydagi suvni koʻrsatadi.
- Sentinel-2 surati radardan taxminan **19 soat oldin** olingan, ayrim farqlar vaqt bilan bogʻliq.
- Oʻsimliklar ostidagi va binolar yonidagi suv koʻrinmaydi (ikki karra qaytish, double bounce).
- Sugʻorilgan nam tuproq soxta dogʻlar berishi mumkin; −15 dB chegarasi va VH sharti buni kamaytiradi.
- OSM yoʻllari 2020-yildan keyingi maʼlumot, shuning uchun yoʻl uzunliklari **taxminiy**.
- Suv bosgan hududda boʻlish **ehtimoliy taʼsirni bildiradi, tasdiqlangan zararni emas**.

## Maʼlumot manbalari

Oʻzgartirilgan Copernicus Sentinel-1 va Sentinel-2 maʼlumotlari (2020); ESA WorldCover 2020 (CC BY 4.0);
JRC Global Surface Water (Pekel va boshq., 2016); © OpenStreetMap ishtirokchilari (ODbL); Copernicus EMS Global Flood
Monitoring (Copernicus Emergency Management Service maʼlumotlari, 2020); JRC GHSL R2023A © European Union (CC BY 4.0);
WorldPop 2020 (CC BY 4.0); Copernicus DEM GLO-30.

## Sunʼiy intellektdan foydalanish

Jamoa kod yozish va matn qoralamalarini tayyorlash (shu jumladan ushbu tarjima) uchun sunʼiy intellekt
yordamchilaridan foydalangan. Har bir raqam va har bir uslubiy qarorni jamoa oʻzi tekshirgan.
