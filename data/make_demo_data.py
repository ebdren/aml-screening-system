"""Builds the invented demo data. No real customer or Egyptian list data is used.
Invented national IDs use governorate code 99, which does not exist."""
import csv, random, pathlib
R = random.Random(20261222); D = pathlib.Path(__file__).parent
G = [("محمد","Mohamed"),("أحمد","Ahmed"),("محمود","Mahmoud"),("مصطفى","Mostafa"),("إبراهيم","Ibrahim"),("عبد الله","Abdullah"),
     ("عبد الرحمن","Abdelrahman"),("خالد","Khaled"),("طارق","Tarek"),("يوسف","Youssef"),("حسن","Hassan"),("حسين","Hussein"),("علي","Ali"),
     ("عمر","Omar"),("كريم","Karim"),("ياسر","Yasser"),("هشام","Hesham"),("شريف","Sherif"),("وائل","Wael"),("سامح","Sameh"),("أيمن","Ayman"),
     ("عماد","Emad"),("رامي","Ramy"),("تامر","Tamer"),("جمال","Gamal"),("سعيد","Said"),("فتحي","Fathy"),("رضا","Reda"),("نبيل","Nabil"),
     ("عادل","Adel"),("ماهر","Maher"),("صلاح","Salah"),("عبد العزيز","Abdelaziz"),("إسماعيل","Ismail"),("زكريا","Zakaria"),("سيف الدين","Seif Eldin")]
W = [("فاطمة","Fatma"),("منى","Mona"),("هدى","Hoda"),("سارة","Sara"),("نورهان","Nourhan"),("مريم","Mariam"),("ياسمين","Yasmin"),("دينا","Dina")]
# made-up banned family names (FL) and customer family names (FC); combinations are random, any resemblance is coincidental
FL = [("الزهراوندي","Elzahrawandy"),("القمراني","Elqomrany"),("البرشومي","Elbarshoumy"),("الدلتاوي","Eldeltawy"),("الشمندوري","Elshamandoury"),
      ("الطحروفي","Eltahroufy"),("الفنارجي","Elfanargy"),("الغزلاوي","Elghazlawy"),("السكنبراوي","Elsakanbrawy"),("الخوصاوي","Elkhosawy")]
FC = [("النخلاوي","Elnakhlawy"),("البستانجي","Elbostangy"),("المرجاوي","Elmargawy"),("الصفصافي","Elsafsafy"),("الكتاتني","Elkatatny"),
      ("العنبري","Elanbary"),("الورداني","Elwardany"),("الجبلاوي","Elgablawy"),("الترعاوي","Elteraawy"),("الياقوتي","Elyakouty")]
used = set()
def nid():
    while True:
        y = R.randint(55, 99)
        s = f"2{y:02d}{R.randint(1,12):02d}{R.randint(1,28):02d}99{R.randint(0,99999):05d}"
        if s[-4:] not in used: used.add(s[-4:]); return s
def person(fam, women=False):
    a = [R.choice(W if women else G)] + R.sample(G, 2) + [R.choice(fam)]
    return " ".join(x[0] for x in a), " ".join(x[1] for x in a)
def write(name, rows, head):
    with open(D/name, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(head); w.writerows(rows)
H = ["list_no","name_ar","name_en","national_id_masked","kind"]
loc, full = [], {}
for i in range(1, 61):
    ar, en = person(FL, i % 9 == 0); n = nid(); full[f"DL-{i:03d}"] = n
    masked = "" if i % 6 == 0 else "*"*10 + n[-4:]
    loc.append([f"DL-{i:03d}", ar, en, masked, "person"])
write("local_v1.csv", loc, H)
cust = [[f"C-{i:03d}", *person(FC, i % 5 == 0), nid()] for i in range(1, 13)]
cust[5] = ["C-006", "أيمن فتحي رضا الورداني", "Ayman Fathy Reda Elwardany", nid()]
# customer C-007 becomes banned in v2: same person, different spelling, visible digits agree
cust[6] = ["C-007", "أحمد عبد الرحمن إبراهيم الصفصافي", "Ahmed Abdelrahman Ibrahim Elsafsafy", nid()]
write("customers.csv", cust, ["code","name_ar","name_en","national_id"])
v2 = [r for r in loc if r[0] != "DL-014"] + [["DL-061","احمد عبدالرحمن ابراهيم الصفصافى","Ahmad Abdul Rahman Ibrahim El Safsafi","*"*10+cust[6][3][-4:],"person"]]
write("local_v2.csv", v2, H)
write("local_incomplete.csv", v2[:int(len(v2)*0.6)], H)
(D/"local_broken.csv").write_text("<html><body>503 Service Unavailable</body></html>", encoding="utf-8")
un = [[*person(FC, i % 4 == 0), nid()] for i in range(100)]
write("test_unlisted_customers.csv", un, ["name_ar","name_en","national_id"])
write("demo_full_ids.csv", [[k,v] for k,v in full.items()], ["list_no","national_id"])
