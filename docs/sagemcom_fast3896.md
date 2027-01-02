# Sagemcom F@st 3896

**Típus:** DOCSIS 3.1

- DOCSIS csatornák, jelszintek, SNR, forgalom, eseménynapló.
- Igazolt router módban Wi-Fi, vendéghálózat, TCP/UDP porttovábbítás és DMZ; bridge módban csak megfigyelés.
- A FAST3896_MAGYAR_sw18.83.17.20i-2 firmware-en router módban, aktív Band Steering és azonos hálózatnév és titkosítás mellett a két fő sáv jelszava együtt módosítható. A két parancs nyugtázása után próbáld ki az új jelszót. A vendéghálózati jelszó nem módosítható.
- Tesztelt firmware: FAST3896_MAGYAR_sw23.83.19.23q-10 (bridge), sw18.83.17.20i-2 (router).

[A közös integráció telepítése és hibabejelentés](../README.md)

Alap: [Gustavo Duarte haos-sagemcom-fast3896 projektje](https://github.com/gugahdl/haos-sagemcom-fast3896), MIT licenc.
