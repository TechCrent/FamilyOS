"""Fictional five-generation cast. Every legal name ends in (Dev).

Preferred names carry a surname so the tree reads clearly: people born into
the family show Family, and people who married in show the surname they
were born with (Efua Mensah, Comfort Addo, Joseph Asante, ...). Children
carry their father's surname, so a daughter's children show his.
"""

import datetime

D = datetime.date

# key, legal name, preferred, born, died or None, gender, town, branch
PEOPLE = [
    # Generation 1
    ("kojo", "Kojo Appiah (Dev)", "Kojo Appiah", D(1910, 3, 4), D(1988, 11, 2), "male", "Accra", "accra"),
    ("efua", "Efua Mensah Family (Dev)", "Efua Mensah", D(1912, 7, 19), D(1994, 2, 14), "female", "Accra", "accra"),
    # Generation 2
    ("yaw", "Yaw Appiah (Dev)", "Yaw Appiah", D(1930, 1, 8), D(2010, 5, 12), "male", "Accra", "accra"),
    ("akosua", "Akosua Owusu Family (Dev)", "Akosua Owusu", D(1932, 9, 2), D(2015, 8, 20), "female", "Accra", "accra"),
    ("abena", "Abena Appiah (Dev)", "Abena Appiah", D(1933, 4, 22), None, "female", "Kumasi", "kumasi"),
    ("joseph", "Joseph Asante (Dev)", "Joseph Asante", D(1931, 12, 1), D(2008, 3, 3), "male", "Kumasi", "kumasi"),
    ("nana", "Nana Opoku (Dev)", "Nana Opoku", D(1935, 2, 2), None, "male", "Kumasi", "kumasi"),
    ("kofi", "Kofi Appiah (Dev)", "Kofi Appiah", D(1936, 6, 15), D(2019, 1, 30), "male", "Kumasi", "kumasi"),
    ("ama_g2", "Ama Boateng Family (Dev)", "Ama Boateng", D(1938, 2, 11), None, "female", "Kumasi", "kumasi"),
    # Generation 3
    ("kwabena", "Kwabena Appiah (Dev)", "Kwabena Appiah", D(1950, 5, 17), None, "male", "Accra", "accra"),
    ("comfort", "Comfort Addo Family (Dev)", "Comfort Addo", D(1949, 8, 9), None, "female", "Accra", "accra"),
    ("ebo", "Ebo Appiah (Dev)", "Ebo Appiah", D(1953, 11, 3), D(2018, 4, 1), "male", "Accra", "accra"),
    ("aba", "Aba Sarpong Family (Dev)", "Aba Sarpong", D(1954, 1, 28), None, "female", "Accra", "accra"),
    ("akua", "Akua Asante Ofori (Dev)", "Akua Asante", D(1954, 3, 14), None, "female", "Kumasi", "kumasi"),
    ("kwame_asante", "Kwame Ofori (Dev)", "Kwame Ofori", D(1952, 7, 7), None, "male", "Kumasi", "kumasi"),
    ("yaw_opoku", "Yaw Opoku (Dev)", "Yaw Opoku", D(1973, 10, 19), None, "male", "Kumasi", "kumasi"),
    ("adjoa", "Adjoa Appiah Boateng (Dev)", "Adjoa Appiah", D(1958, 2, 2), None, "female", "Kumasi", "kumasi"),
    ("kwadwo", "Kwadwo Boateng (Dev)", "Kwadwo Boateng", D(1956, 9, 9), None, "male", "Kumasi", "kumasi"),
    ("kwame_snr", "Kwame Appiah Snr (Dev)", "Kwame Appiah Snr", D(1960, 4, 4), None, "male", "Kumasi", "kumasi"),
    # Generation 4
    ("kwesi", "Kwesi Appiah (Dev)", "Kwesi Appiah", D(1968, 2, 14), None, "male", "Accra", "accra"),
    ("esi", "Esi Adjei Family (Dev)", "Esi Adjei", D(1969, 11, 20), None, "female", "Accra", "accra"),
    ("serwaa", "Serwaa Owusu (Dev)", "Serwaa Owusu", D(1967, 5, 5), None, "female", "Accra", "accra"),
    ("kojo_uncle", "Kojo Appiah Jnr (Dev)", "Kojo Appiah Jnr", D(1970, 6, 1), None, "male", "Accra", "accra"),
    ("adwoa", "Adwoa Darko Family (Dev)", "Adwoa Darko", D(1971, 8, 8), None, "female", "Accra", "accra"),
    ("akosua_g4", "Akosua Appiah (Dev)", "Akosua Appiah", D(1972, 3, 3), None, "female", "Accra", "accra"),
    ("afia", "Afia Appiah Darko (Dev)", "Afia Appiah", D(1974, 9, 9), None, "female", "Accra", "accra"),
    ("kofi_darko", "Kofi Darko (Dev)", "Kofi Darko", D(1972, 1, 1), None, "male", "Accra", "accra"),
    ("ama_asante", "Ama Ofori Antwi (Dev)", "Ama Ofori", D(1976, 4, 4), None, "female", "Kumasi", "kumasi"),
    ("yaw_asante", "Yaw Antwi (Dev)", "Yaw Antwi", D(1974, 2, 2), None, "male", "Kumasi", "kumasi"),
    ("efua_boateng", "Efua Boateng Mensah (Dev)", "Efua Boateng", D(1978, 7, 7), None, "female", "Kumasi", "kumasi"),
    ("joe", "Joe Mensah (Dev)", "Joe Mensah", D(1976, 8, 8), None, "male", "Kumasi", "kumasi"),
    # Generation 5
    ("kwame", "Kwame Appiah (Dev)", "Kwame Appiah", D(1987, 1, 20), None, "male", "Accra", "accra"),
    ("ada", "Ada Appiah (Dev)", "Ada Appiah", D(1990, 4, 12), None, "female", "Accra", "accra"),
    ("fiifi", "Fiifi Appiah (Dev)", "Fiifi Appiah", D(2001, 3, 3), None, "male", "Accra", "accra"),
    ("kofi_adopted", "Kofi Amoah Appiah (Dev)", "Kofi Amoah Appiah", D(2012, 9, 9), None, "male", "Accra", "accra"),
    ("abena_jnr", "Abena Appiah Jnr (Dev)", "Abena Appiah Jnr", D(2011, 6, 1), None, "female", "Accra", "accra"),
    ("ama_cousin", "Ama Appiah Quaye (Dev)", "Ama Appiah", D(1992, 5, 5), None, "female", "Accra", "accra"),
    ("nii", "Nii Quaye (Dev)", "Nii Quaye", D(1991, 12, 12), None, "male", "Accra", "accra"),
    ("kojo_darko", "Kojo Darko (Dev)", "Kojo Darko", D(1994, 8, 8), None, "male", "Accra", "accra"),
    ("akosua_asante", "Akosua Antwi (Dev)", "Akosua Antwi", D(1996, 1, 15), None, "female", "Kumasi", "kumasi"),
    ("kwesi_boateng", "Kwesi Mensah (Dev)", "Kwesi Mensah", D(1998, 10, 10), None, "male", "Kumasi", "kumasi"),
    # Extended family with no parent link. They stay members, not generation 5.
    ("maame", "Maame Serwaa Ankrah (Dev)", "Maame Serwaa Ankrah", D(1950, 1, 1), None, "female", "Accra", "accra"),
    ("paa", "Paa Kwesi Boakye (Dev)", "Paa Kwesi Boakye", D(1975, 2, 2), None, "male", "Kumasi", "kumasi"),
]

# Legal names used by earlier versions of this cast. A re-seed renames these
# records in place instead of adding a second copy of the person.
RENAMED = {
    "Comfort Mensah Family (Dev)": "Comfort Addo Family (Dev)",
    "Aba Sarpong (Dev)": "Aba Sarpong Family (Dev)",
    "Akua Asante (Dev)": "Akua Asante Ofori (Dev)",
    "Kwame Asante (Dev)": "Kwame Ofori (Dev)",
    "Adjoa Appiah (Dev)": "Adjoa Appiah Boateng (Dev)",
    "Adwoa Darko (Dev)": "Adwoa Darko Family (Dev)",
    "Afia Appiah (Dev)": "Afia Appiah Darko (Dev)",
    "Ama Asante (Dev)": "Ama Ofori Antwi (Dev)",
    "Yaw Asante (Dev)": "Yaw Antwi (Dev)",
    "Efua Boateng (Dev)": "Efua Boateng Mensah (Dev)",
    "Kofi Adopted Family (Dev)": "Kofi Amoah Family (Dev)",
    "Ama Appiah (Dev)": "Ama Appiah Quaye (Dev)",
    "Akosua Asante (Dev)": "Akosua Antwi (Dev)",
    "Kwesi Boateng (Dev)": "Kwesi Mensah (Dev)",
    "Maame Serwaa (Dev)": "Maame Serwaa Ankrah (Dev)",
    "Paa Kwesi (Dev)": "Paa Kwesi Boakye (Dev)",
}

# Biological parent: (parent, child). Recorded oldest generation first.
PARENTS = [
    ("kojo", "yaw"), ("efua", "yaw"),
    ("kojo", "abena"), ("efua", "abena"),
    ("kojo", "kofi"), ("efua", "kofi"),
    ("yaw", "kwabena"), ("akosua", "kwabena"),
    ("yaw", "ebo"), ("akosua", "ebo"),
    ("abena", "akua"), ("joseph", "akua"),
    ("abena", "yaw_opoku"), ("nana", "yaw_opoku"),
    ("kofi", "adjoa"), ("ama_g2", "adjoa"),
    ("kofi", "kwame_snr"), ("ama_g2", "kwame_snr"),
    ("kwabena", "kwesi"), ("comfort", "kwesi"),
    ("kwabena", "kojo_uncle"), ("comfort", "kojo_uncle"),
    ("kwabena", "akosua_g4"), ("comfort", "akosua_g4"),
    ("ebo", "afia"), ("aba", "afia"),
    ("akua", "ama_asante"), ("kwame_asante", "ama_asante"),
    ("adjoa", "efua_boateng"), ("kwadwo", "efua_boateng"),
    ("kwesi", "kwame"), ("esi", "kwame"),
    ("kwesi", "ada"), ("esi", "ada"),
    ("kwesi", "fiifi"), ("serwaa", "fiifi"),
    ("kojo_uncle", "ama_cousin"), ("adwoa", "ama_cousin"),
    ("kojo_uncle", "abena_jnr"), ("adwoa", "abena_jnr"),
    ("afia", "kojo_darko"), ("kofi_darko", "kojo_darko"),
    ("ama_asante", "akosua_asante"), ("yaw_asante", "akosua_asante"),
    ("efua_boateng", "kwesi_boateng"), ("joe", "kwesi_boateng"),
]

ADOPTIVE = [("kwesi", "kofi_adopted"), ("esi", "kofi_adopted")]

# (a, b, start, end or None). End marks a former spouse.
SPOUSES = [
    ("kojo", "efua", D(1928, 6, 1), None),
    ("yaw", "akosua", D(1950, 1, 1), None),
    ("abena", "joseph", D(1952, 4, 1), D(1970, 1, 1)),
    ("abena", "nana", D(1972, 8, 1), None),
    ("kofi", "ama_g2", D(1956, 3, 1), None),
    ("kwabena", "comfort", D(1967, 5, 1), None),
    ("ebo", "aba", D(1972, 2, 1), None),
    ("akua", "kwame_asante", D(1974, 6, 1), None),
    ("adjoa", "kwadwo", D(1976, 9, 1), None),
    ("kwesi", "serwaa", D(1998, 1, 1), D(2004, 6, 1)),
    ("kwesi", "esi", D(1986, 4, 12), None),
    ("kojo_uncle", "adwoa", D(1990, 7, 1), None),
    ("afia", "kofi_darko", D(1992, 3, 1), None),
    ("ama_asante", "yaw_asante", D(1994, 5, 1), None),
    ("efua_boateng", "joe", D(1996, 8, 1), None),
    ("ama_cousin", "nii", D(2016, 12, 1), None),
]

SIBLINGS = [
    ("yaw", "abena"), ("yaw", "kofi"), ("abena", "kofi"),
    ("kwabena", "ebo"),
    ("adjoa", "kwame_snr"),
    ("kwesi", "kojo_uncle"), ("kwesi", "akosua_g4"), ("kojo_uncle", "akosua_g4"),
    ("ada", "kwame"),
]

HALF = [("akua", "yaw_opoku"), ("fiifi", "ada"), ("fiifi", "kwame")]

# In-laws and people who are extended family without a parent chain.
EXTENDED = [("adwoa", "kwesi"), ("nii", "ada"), ("maame", "kwabena"), ("paa", "adjoa")]

# Friends are not family members. category is a D03 social category.
FRIENDS = [
    ("Elsie Quartey (Dev)", "friend", "School friend in Accra."),
    ("Daniel Owusu (Dev)", "friend", "University friend."),
    ("Nana Yaa Appiah (Dev)", "mentor", "Mentor from Ada's first job."),
    ("Samuel Tetteh (Dev)", "friend", "Neighbour."),
    ("Abena Osei (Dev)", "friend", "Choir friend."),
    ("Malik Ibrahim (Dev)", "friend", "Football club friend."),
]

PROFESSIONALS = [
    ("Dr Lena Owusu (Dev)", "doctor", "Korle Clinic (Dev)", "doctor@korle.example"),
    ("Ama Badu (Dev)", "solicitor", "Badu Chambers (Dev)", "ama.badu@chambers.example"),
    ("Kweku Annan (Dev)", "contractor", "Annan Works (Dev)", "kweku@annan-works.example"),
]

ACCOUNTS = {
    "ada": ("ada", "ada@example.local"),
    "kwame": ("kwame", "kwame@example.local"),
}

DEV_PASSWORD = "DevPassword123!"
FAMILY_SLUG = "family-dev"
