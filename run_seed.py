import getpass
import json
import os

import paramiko

data = [{"fn": "Afetane", "ln": "Evina Ted Grimbert", "dob": "1980-09-11", "doj": "2016-10-10"}, {"fn": "Bodo", "ln": "M'boa Eva Laetitia", "dob": "1988-11-11", "doj": "2016-10-10"}, {"fn": "Muke", "ln": "Judith Alobwede", "dob": "1980-05-15", "doj": "2016-10-10"}, {"fn": "Wilson", "ln": "Njila Benlah", "dob": "1981-06-08", "doj": "2016-10-10"}, {"fn": "Tahnteng", "ln": "Delphine Nchehmi", "dob": "1974-05-22", "doj": "2016-10-10"}, {"fn": "Mbang", "ln": "Ruben Ledoux", "dob": "1987-01-31", "doj": "2016-10-10"}, {"fn": "Ndonkou", "ln": "Elat Bernadette", "dob": "1992-02-27", "doj": "2016-10-10"}, {"fn": "Ebot", "ln": "Ferdinand Ayamba", "dob": "1989-03-18", "doj": "2016-10-10"}, {"fn": "Agwe", "ln": "Roland Choo", "dob": "1981-10-21", "doj": "2016-10-10"}, {"fn": "Ebaiarrey", "ln": "Fritzelen Eyere", "dob": "1988-01-20", "doj": "2016-10-10"}, {"fn": "Tchouyo", "ln": "Tougnia Martin Olivier", "dob": "1976-12-07", "doj": "2016-11-21"}, {"fn": "Notuom", "ln": "Signe Arlette Josiane", "dob": "1984-10-07", "doj": "2016-12-01"}, {"fn": "Henry", "ln": "Ebong Nkumbe", "dob": "1971-06-26", "doj": "2017-01-01"}, {"fn": "Machiba", "ln": "Jean Paul", "dob": "1986-05-04", "doj": "2017-02-01"}, {"fn": "Bongajum", "ln": "Abel Keelen", "dob": "1987-09-21", "doj": "2017-04-01"}, {"fn": "Yande", "ln": "John Tah", "dob": "1982-02-15", "doj": "2017-04-01"}, {"fn": "Ngwemukum", "ln": "Constance", "dob": "1970-07-26", "doj": "2017-04-17"}, {"fn": "Kully", "ln": "Fole Pega", "dob": "1993-09-01", "doj": "2017-10-01"}, {"fn": "Ngninkeu", "ln": "Fadimatou Maeva", "dob": "1992-10-30", "doj": "2017-10-01"}, {"fn": "Forche", "ln": "Sylvie Buswine", "dob": "1995-10-10", "doj": "2017-10-01"}, {"fn": "Makendi", "ln": "Marie Josiane", "dob": "1987-12-28", "doj": "2017-10-01"}, {"fn": "Bose", "ln": "Nicoline Biy", "dob": "1991-12-08", "doj": "2017-10-01"}, {"fn": "Messanga", "ln": "Olivier Georges", "dob": "1987-10-18", "doj": "2017-10-01"}, {"fn": "Essengue", "ln": "Murielle Gwladys", "dob": "1993-07-02", "doj": "2017-10-01"}, {"fn": "Ndon-Akou", "ln": "Elad Adeline", "dob": "1988-10-20", "doj": "2017-10-01"}, {"fn": "Temgoua", "ln": "Flora Ingrid", "dob": "1991-01-05", "doj": "2018-01-01"}, {"fn": "Enow", "ln": "Mbu James", "dob": "1971-06-11", "doj": "2017-08-14"}, {"fn": "Ngoumou", "ln": "Ada Edwige", "dob": "1988-04-09", "doj": "2018-04-01"}, {"fn": "Essama", "ln": "Atangana Thomas D'aquin", "dob": "1991-01-28", "doj": "2018-01-01"}, {"fn": "Eyebe", "ln": "Awana Joseph", "dob": "1989-08-26", "doj": "2018-01-01"}, {"fn": "Tchamako", "ln": "Tchoua Epse Njofang Cathy Anneke", "dob": "1978-06-14", "doj": "2018-01-10"}, {"fn": "Amogo", "ln": "Fouda Marie Charlotte", "dob": "1984-05-31", "doj": "2018-07-01"}, {"fn": "Simo", "ln": "Ouabo Lucie Flore", "dob": "1989-09-22", "doj": "2018-07-01"}, {"fn": "Meyongo", "ln": "Gaston Aristide", "dob": "1988-08-29", "doj": "2018-07-01"}, {"fn": "Metta", "ln": "Ivo Mokwe", "dob": "1993-05-05", "doj": "2018-07-01"}, {"fn": "Bitom", "ln": "David Ren\u00e9", "dob": "1990-02-17", "doj": "2018-07-01"}, {"fn": "Ndzi", "ln": "Hilda Ginje", "dob": "1985-12-08", "doj": "2018-07-01"}, {"fn": "Michael", "ln": "Ayuk Ndifon", "dob": "1972-03-25", "doj": "2018-02-01"}, {"fn": "Mendah", "ln": "Ernest Kelese", "dob": "1968-12-20", "doj": "2018-05-01"}, {"fn": "Anapa", "ln": "Mah Alexia", "dob": "1991-05-01", "doj": "2019-01-01"}, {"fn": "Antoine", "ln": "Guy Njoh Essobe", "dob": "1987-05-07", "doj": "2019-01-01"}, {"fn": "Mbida", "ln": "Amougou Georges Fabrice", "dob": "1990-06-05", "doj": "2019-01-01"}, {"fn": "Onana", "ln": "Ottou Jean Pierre", "dob": "1993-09-07", "doj": "2019-01-01"}, {"fn": "Deng", "ln": "Theresia Musi", "dob": "1993-08-30", "doj": "2019-01-01"}, {"fn": "Nkumbe", "ln": "Priscillia Senge", "dob": "1989-04-21", "doj": "2019-01-01"}, {"fn": "Meh", "ln": "Clara Ezia", "dob": "1988-10-02", "doj": "2019-01-01"}, {"fn": "Helles", "ln": "Colette Armelle Gaelle", "dob": "1983-09-11", "doj": "2019-05-01"}, {"fn": "David", "ln": "Ngome Njabe", "dob": "1980-07-09", "doj": "2019-08-01"}, {"fn": "Fathan", "ln": "Brigitte", "dob": "1993-02-27", "doj": "2019-05-01"}, {"fn": "Nkoa", "ln": "Onana Nkoa Christ", "dob": "1990-06-09", "doj": "2020-01-01"}, {"fn": "Ndzobo", "ln": "Ndongo Anselme Anicet", "dob": "1991-02-25", "doj": "2020-01-01"}, {"fn": "Youmen", "ln": "Yomba Ghislaine", "dob": "1989-07-05", "doj": "2020-01-01"}, {"fn": "Domkem", "ln": "Mbougueng Sandrine", "dob": "1987-09-29", "doj": "2020-01-01"}, {"fn": "Bofia", "ln": "Nkama Xaverie Laure", "dob": "1991-05-31", "doj": "2020-01-01"}, {"fn": "Matheus", "ln": "Joseph  Hermes", "dob": "1994-05-16", "doj": "2020-01-01"}, {"fn": "Noah", "ln": "Asse Claire Viviane", "dob": "1994-07-02", "doj": "2020-01-01"}, {"fn": "Kouatcho", "ln": "Tchuidjang Virginia", "dob": "1995-09-18", "doj": "2020-01-01"}, {"fn": "Tchuindem", "ln": "Ndjinga St\u00e9phanie Flaviette", "dob": "1975-07-19", "doj": "2020-02-01"}, {"fn": "Eposi", "ln": "A Assiang Daisy", "dob": "1991-05-05", "doj": "2021-01-01"}, {"fn": "Jibia", "ln": "Djomo Epse Fossouo Gaelle", "dob": "1987-03-06", "doj": "2021-04-01"}, {"fn": "Muluh", "ln": "Laura Mengwi", "dob": "2001-04-24", "doj": "2021-01-01"}, {"fn": "Onana", "ln": "Stevie Leonel", "dob": "1989-04-18", "doj": "2021-01-01"}, {"fn": "Noah", "ln": "Dieudonne Noel", "dob": "1991-12-24", "doj": "2021-01-01"}, {"fn": "Tata", "ln": "Godwin Anong", "dob": "1985-08-14", "doj": "2021-01-01"}, {"fn": "Mebune", "ln": "Mechane Martha", "dob": "1999-12-11", "doj": "2022-04-18"}, {"fn": "Emade", "ln": "Ketchemen Nerice Francine", "dob": "1990-01-02", "doj": "2022-07-18"}, {"fn": "Abamboh", "ln": "Emmanuel Nyangwen", "dob": "1992-12-23", "doj": "2023-01-01"}, {"fn": "Njoya", "ln": "Njankouo Abdel Gaphar", "dob": "1997-01-07", "doj": "2023-01-01"}, {"fn": "Awono", "ln": "Belibi Joseph Fabrice", "dob": "1993-11-16", "doj": "2023-01-01"}, {"fn": "Engonga", "ln": "Abada Olivier Philippe", "dob": "1992-06-21", "doj": "2023-01-01"}, {"fn": "Acha", "ln": "Lovette Ngo", "dob": "1991-07-30", "doj": "2023-02-01"}, {"fn": "Miyoh", "ln": "Noukoumi Valerie Sylvie", "dob": "1982-01-22", "doj": "2023-01-01"}, {"fn": "Diom", "ln": "Clarence Kimbi", "dob": "1975-06-03", "doj": "2023-01-01"}, {"fn": "Nfor", "ln": "Cosmas Linwe", "dob": "1986-09-26", "doj": "2023-01-01"}, {"fn": "Gendron", "ln": "Mbida Felix", "dob": "1996-04-08", "doj": "2023-01-01"}, {"fn": "Edoa", "ln": "Nomo Boniface Donadi", "dob": "1997-07-04", "doj": "2023-01-01"}, {"fn": "Gocheda", "ln": "Paul", "dob": "2005-06-12", "doj": "2023-01-01"}, {"fn": "Nke", "ln": "Mvondo Olivier Brice", "dob": "1996-03-18", "doj": "2023-01-01"}, {"fn": "Alima", "ln": "Mball Yves Martial", "dob": "1979-09-08", "doj": "2023-01-01"}, {"fn": "Awah", "ln": "Emmanuel", "dob": "1980-12-21", "doj": "2023-01-01"}, {"fn": "Yong", "ln": "Eric Mbangsi", "dob": "1991-06-23", "doj": "2023-02-13"}, {"fn": "Ambanasom", "ln": "Cyril Awah", "dob": "1990-08-22", "doj": "2023-04-01"}, {"fn": "Norbert", "ln": "Fofeyin Ndifon", "dob": "1989-06-06", "doj": "2023-04-01"}, {"fn": "Ngolle", "ln": "Pascal", "dob": "1979-02-15", "doj": "2023-05-15"}, {"fn": "Ewang", "ln": "Sube Simon", "dob": "1989-02-20", "doj": "2023-06-01"}, {"fn": "Tatah", "ln": "Milton Babila", "dob": "1996-05-07", "doj": "2023-06-01"}, {"fn": "Gabva", "ln": "Vanel Sama", "dob": "1996-02-16", "doj": "2023-12-01"}, {"fn": "Neme", "ln": "Essimi Christian Godwill", "dob": "1998-10-19", "doj": "2024-01-01"}, {"fn": "Mbala", "ln": "Mbala Yannick", "dob": "1997-10-01", "doj": "2024-01-01"}, {"fn": "Etoa", "ln": "Ebode Blaise Ernest", "dob": "1996-08-12", "doj": "2024-01-01"}, {"fn": "Mvondo", "ln": "Nicolas Steve Paefait", "dob": "1990-01-09", "doj": "2024-01-01"}, {"fn": "Temdemnou", "ln": "Dadji Joel Idriss", "dob": "2000-01-27", "doj": "2024-01-01"}, {"fn": "Chin", "ln": "Basile Sahnyuy", "dob": "1997-02-10", "doj": "2024-01-01"}, {"fn": "Ngamfon", "ln": "Chung Noel", "dob": "1996-12-25", "doj": "2024-01-01"}, {"fn": "Eloundou", "ln": "Okoa Celestine", "dob": "1989-06-11", "doj": "2024-01-01"}, {"fn": "Hadidja", "ln": "Hilfa Ahmadou", "dob": "1996-04-01", "doj": "2025-01-01"}, {"fn": "Ilyassa", "ln": "Moussa", "dob": "1995-04-10", "doj": "2025-01-01"}, {"fn": "Besong", "ln": "Bryan Ebai", "dob": "2005-01-01", "doj": "2025-01-01"}, {"fn": "Ombala", "ln": "Nke Hyacinthe Junior", "dob": "1994-07-17", "doj": "2025-01-01"}, {"fn": "Bei", "ln": "Blandine Nkeng", "dob": "1991-10-08", "doj": "2025-01-01"}, {"fn": "Atanga", "ln": "Lovert Funye", "dob": "1988-04-15", "doj": "2026-01-01"}, {"fn": "Mukthar", "ln": "Salim Yakubu", "dob": "1994-04-09", "doj": "2025-06-01"}, {"fn": "Fonweban", "ln": "Frank Nkfusai", "dob": "1996-06-02", "doj": "2025-06-01"}, {"fn": "Ngolo", "ln": "Ateba Gabiel Serge", "dob": "1983-04-07", "doj": "2025-06-01"}, {"fn": "Ndi", "ln": "Kennedy Ngi", "dob": "1989-10-25", "doj": "2025-07-01"}, {"fn": "Mvondo", "ln": "Ambani Amour Mauzard", "dob": "1999-07-21", "doj": "2025-07-01"}, {"fn": "Lambe", "ln": "Lambe", "dob": "2002-03-12", "doj": "2025-07-01"}, {"fn": "Taato", "ln": "Douanla Boris", "dob": "1998-08-12", "doj": "2025-07-01"}, {"fn": "Beyene", "ln": "Abondo Salome Clemence", "dob": "1989-01-02", "doj": "2025-07-01"}, {"fn": "Bakoh", "ln": "Ndingkokhar", "dob": "1987-11-01", "doj": "2025-07-01"}, {"fn": "Yamguet", "ln": "Carine Zita", "dob": "1986-08-01", "doj": "2025-07-01"}, {"fn": "Enongene", "ln": "Kange Essambe Rufus", "dob": "1995-01-15", "doj": "2025-07-01"}, {"fn": "Alice", "ln": "Erim Ebai", "dob": "1992-07-07", "doj": "2025-07-01"}, {"fn": "Maninang", "ln": "Mbogni Alessa", "dob": "1993-06-15", "doj": "2025-08-01"}, {"fn": "Mvondo", "ln": "Tsanga Richard Francisque", "dob": "1990-08-13", "doj": "2025-09-01"}, {"fn": "Mokom", "ln": "Bikola Guy Arnaud", "dob": "1996-01-21", "doj": "2026-01-01"}, {"fn": "Essomba", "ln": "Zoa Christian", "dob": "2004-02-21", "doj": "2026-01-01"}, {"fn": "Ransom", "ln": "Ewang Nziege", "dob": "2006-04-29", "doj": "2026-01-01"}, {"fn": "Batogno", "ln": "Florent Junoir", "dob": "2003-09-01", "doj": "2026-01-01"}, {"fn": "Mbeng", "ln": "Basil Nkwain", "dob": "2006-09-24", "doj": "2026-01-01"}, {"fn": "Ayuk-Etang", "ln": "Ornella Enow -Vekok", "dob": "1984-11-16", "doj": "2026-01-01"}, {"fn": "Makoge", "ln": "Christelle Senge", "dob": "1991-10-10", "doj": "2026-01-01"}, {"fn": "Fru", "ln": "Mukete Arnold Mofor", "dob": "1986-10-09", "doj": "2026-01-01"}, {"fn": "Nlende", "ln": "Mengalle Britha", "dob": "1992-04-27", "doj": "2026-01-01"}, {"fn": "Doffio", "ln": "Darman Kevin", "dob": "1998-09-27", "doj": "2024-01-01"}, {"fn": "Mfonyoumdi", "ln": "Epse Mani Aloa Claire Alexandra", "dob": "1990-01-01", "doj": "2024-08-01"}, {"fn": "Tcheda", "ln": "Njakou Myleine Justine", "dob": "1990-01-01", "doj": "2024-08-01"}, {"fn": "Ngaroua", "ln": "Adam Esdras", "dob": "1990-01-01", "doj": "2024-08-01"}, {"fn": "Ovozobo", "ln": "Marie Leger", "dob": "1997-04-27", "doj": "2025-06-01"}, {"fn": "Waani", "ln": "Salmana Jean", "dob": "1990-05-07", "doj": "2025-06-01"}, {"fn": "Adawiyatou", "ln": "Nguerbela Nana", "dob": "1995-03-13", "doj": "2025-06-01"}, {"fn": "Nnanga", "ln": "Edjimbi Yvana Rose", "dob": "1996-06-10", "doj": "2025-06-01"}, {"fn": "Agapele", "ln": "Wassouo Prosper", "dob": "1993-08-17", "doj": "2025-06-01"}, {"fn": "Ngoche", "ln": "Pevetmi Isabelle", "dob": "1995-03-28", "doj": "2025-06-01"}, {"fn": "Kouam", "ln": "Berenice", "dob": "1988-08-15", "doj": "2025-06-01"}, {"fn": "Ngo", "ln": "Biboum Ruth Victoire", "dob": "2000-04-13", "doj": "2026-02-01"}, {"fn": "Nungha", "ln": "Babila Bless", "dob": "2002-12-25", "doj": "2026-03-01"}, {"fn": "Zibi", "ln": "Nga Ekono Brice", "dob": "2007-09-21", "doj": "2026-03-01"}, {"fn": "Abouang", "ln": "Lea Brigitte Ornella", "dob": "2001-09-04", "doj": "2026-03-01"}, {"fn": "Abeng", "ln": "Ngono Genevieve Popina", "dob": "2008-10-11", "doj": "2026-03-01"}, {"fn": "Mbroh", "ln": "Tahu Livinus", "dob": "1996-02-27", "doj": "2026-03-01"}, {"fn": "Tchoffo", "ln": "Pitio Emelda", "dob": "2002-09-02", "doj": "2026-03-01"}, {"fn": "Sylvie", "ln": "Munsi", "dob": "1995-03-19", "doj": "2026-03-01"}, {"fn": "Ngono", "ln": "Mbezele Marie", "dob": "2001-01-27", "doj": "2026-03-01"}, {"fn": "Mbuh", "ln": "Christbel Nah", "dob": "2001-09-24", "doj": "2026-03-01"}, {"fn": "Echu", "ln": "Valentine Anang", "dob": "1998-07-03", "doj": "2026-03-01"}, {"fn": "Mandela", "ln": "Nelson", "dob": "1997-03-09", "doj": "2026-03-01"}, {"fn": "Njanko", "ln": "Kaminissi Adolph Casimir", "dob": "1999-07-14", "doj": "2026-03-01"}]

# Write the Django script that will run on the VPS
django_script = """import django, os, sys, json
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "leave_system.settings")
sys.path.insert(0, "/var/www/hrm")
django.setup()

from accounts.models import Employee

DATA = JSON_PLACEHOLDER

updated = 0
not_found = []

for row in DATA:
    fn = row["fn"].strip()
    ln = row["ln"].strip()
    dob = row["dob"] or None
    doj = row["doj"] or None

    qs = Employee.objects.filter(user__first_name__iexact=fn, user__last_name__iexact=ln)
    if not qs.exists():
        qs = Employee.objects.filter(user__first_name__iexact=ln, user__last_name__iexact=fn)
    if not qs.exists():
        not_found.append(fn + " " + ln)
        continue

    emp = qs.first()
    fields = []
    if dob:
        emp.date_of_birth = dob
        fields.append("date_of_birth")
    if doj:
        emp.date_joined_company = doj
        fields.append("date_joined_company")
    if fields:
        emp.save(update_fields=fields)
        updated += 1

print("Updated:", updated)
print("Not found (" + str(len(not_found)) + "):")
for n in not_found:
    print(" -", n)
""".replace("JSON_PLACEHOLDER", json.dumps(data))

host = os.environ.get('HRM_SSH_HOST')
username = os.environ.get('HRM_SSH_USER')
if not host or not username:
    raise RuntimeError('Set HRM_SSH_HOST and HRM_SSH_USER before running this maintenance script.')

password = os.environ.get('HRM_SSH_PASSWORD') or getpass.getpass('SSH password: ')
client = paramiko.SSHClient()
client.load_system_host_keys()
client.set_missing_host_key_policy(paramiko.RejectPolicy())
client.connect(host, username=username, password=password, timeout=30)

sftp = client.open_sftp()
with sftp.open('/tmp/seed_staff.py', 'w') as f:
    f.write(django_script)
sftp.close()

_, stdout, stderr = client.exec_command('/var/www/hrm/venv/bin/python3 /tmp/seed_staff.py', timeout=60)
print(stdout.read().decode())
err = stderr.read().decode()
if err:
    print("STDERR:", err[:2000])
client.close()
