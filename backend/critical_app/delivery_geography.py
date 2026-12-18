"""Resolve documented delivery destinations using bounded official reference data."""

from dataclasses import dataclass
import re

from critical_app.punjab_haryana_delivery import PUNJAB_HARYANA_CAMPUSES


STATE_DIRECTORY = "https://www.india.gov.in/directory/web-directory/state-uts"
HINDI_STATE_DIRECTORY = "https://www.myscheme.gov.in/hi/search/state/all-states"
TARGET_STATES = {
    "Punjab": "punjab",
    "Chandigarh": "chandigarh",
    "Himachal Pradesh": "himachal-pradesh",
    "Jammu and Kashmir": "jammu-and-kashmir",
    "Haryana": "haryana",
    "Uttarakhand": "uttarakhand",
}
OUTSIDE_STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam",
    "Bihar", "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Goa", "Gujarat", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Puducherry", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "West Bengal",
)
STATE_ALIASES = {
    "jammu & kashmir": "Jammu and Kashmir",
    "uttaranchal": "Uttarakhand",
    "new delhi": "Delhi",
    "nct of delhi": "Delhi",
    "orissa": "Odisha",
    "pondicherry": "Puducherry",
    "gujrat": "Gujarat",
    "chhatisgarh": "Chhattisgarh",
    "tamilnadu": "Tamil Nadu",
}
STATE_NAMES = {name.casefold(): name for name in (*TARGET_STATES, *OUTSIDE_STATES)} | STATE_ALIASES
HINDI_STATE_NAMES = {
    "पंजाब": "Punjab",
    "चंडीगढ़": "Chandigarh",
    "हिमाचल प्रदेश": "Himachal Pradesh",
    "जम्मू और कश्मीर": "Jammu and Kashmir",
    "हरियाणा": "Haryana",
    "उत्तराखंड": "Uttarakhand",
    "उत्तराखण्ड": "Uttarakhand",
    "उत्तर प्रदेश": "Uttar Pradesh",
}
STATE_ABBREVIATIONS = {"hp": "Himachal Pradesh", "j&k": "Jammu and Kashmir"}
DISTRICTS = {
    "Punjab": (
        "https://int.interface.punjab.gov.in/",
        "Amritsar|Bathinda|Gurdaspur|Jalandhar|Ludhiana|Patiala|Rupnagar",
    ),
    "Assam": ("https://gad.assam.gov.in/about-us/divisions-0", "Sonitpur|Tinsukia"),
    "Karnataka": ("https://uttarakannada.nic.in/en/", "Uttara Kannada"),
    "Ladakh": ("https://ladakh.s3waas.gov.in/", "Leh"),
    "Rajasthan": ("https://rajswasthya.rajasthan.gov.in/link/districtrop.php", "Barmer|Bikaner|Jaisalmer|Jodhpur"),
    "Haryana": (
        "https://www.haryana.gov.in/districts/",
        "Ambala|Jhajjar|Panchkula|Rohtak|Faridabad|Gurugram|Hisar|Karnal|Kurukshetra|Sirsa|Sonipat|Yamunanagar",
    ),
    "Himachal Pradesh": (
        "https://himachal.nic.in/revenue/Content/MenuContent?qs=3fyhxH9mXj1t6SpSu%2FsU%2Fw%3D%3D",
        "Bilaspur|Chamba|Hamirpur|Kangra|Kinnaur|Kullu|Mandi|Shimla|Sirmour|Solan|Una",
    ),
    "Uttarakhand": (
        "https://uttarakhand.s3waas.gov.in/",
        "Almora|Bageshwar|Chamoli|Champawat|Dehradun|Haridwar|Nainital|Pauri Garhwal|"
        "Pithoragarh|Rudraprayag|Tehri Garhwal|Udham Singh Nagar|Uttarkashi",
    ),
    "Jammu and Kashmir": (
        "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2205871&lang=1&reg=1",
        "Anantnag|Doda|Ganderbal|Jammu|Kathua|Kishtwar|Kulgam|Kupwara|Pulwama|Rajauri|Ramban|Reasi|Samba|Srinagar|Udhampur",
    ),
}
# These names also appear as districts in other states. An explicit state may disambiguate them.
AMBIGUOUS_DISTRICTS = {"Bilaspur", "Hamirpur", "Chamba", "Mandi", "Srinagar", "Una"}
AIIMS = r"\b(?:aiims|all india institute of medical sciences)\b"
PGIMER = r"\b(?:pgimer|post ?graduate institute of medical education (?:and|&) research)\b"
GMSH = r"\b(?:g\.?\s*m\.?\s*s\.?\s*h\.?|(?:government|govt\.?|general) multi[ -]?special(?:ity|ty) hospital)\b"
HNB_BASE_HOSPITAL = r"\bh\.?\s*n\.?\s*b\.?\s+(?:(?:govt\.?|government) )?base (?:teaching )?hospital\b"
KICHHA = r"\bki(?:chch|chh|cch|ch)a\b"
KICHHA_REFERENCE = "https://uktenders.gov.in/nicgep/app?component=%24DirectLink&page=FrontEndViewTender&service=direct&sp=Sq1nMnIEgWVAHzcvZ%2FckJ%2FQ%3D%3D"
GMSH_REFERENCE = "https://chandigarhdistrict.nic.in/public-utility/government-medical-college-and-hospital-chandigarh/"
HNB_HOSPITAL_REFERENCE = "https://vcsgsrinagar.org/page/hnb-govt-base-teaching-hospital"
CAMPUS_REFERENCES = (
    ("AIIMS Bilaspur", "Himachal Pradesh", "Bilaspur", AIIMS,
     r"\bchangar palasi(?:a|yan)\b|\baiims[ ,.-]+bilaspur\b",
     "https://hpbilaspur.nic.in/service/aiims-bilaspur-h-p/", ("174001", "174037")),
    ("AIIMS Rishikesh", "Uttarakhand", "Dehradun", AIIMS,
     r"\brishikesh\b|\b(?:virbhadra|veerbhadra)\b",
     "https://aiimsrishikesh.edu.in/a1_1/?page_id=11920", ("249203",)),
    ("AIIMS Satellite Centre Kichha", "Uttarakhand", "Udham Singh Nagar", AIIMS, KICHHA,
     KICHHA_REFERENCE, ("263148",)),
    ("AIIMS Bathinda", "Punjab", "Bathinda", AIIMS, r"\bbathinda\b",
     "https://www.aiimsbathinda.edu.in/Enquiry.aspx", ("151001",)),
    ("AIIMS Jammu", "Jammu and Kashmir", "Samba", AIIMS, r"\b(?:jammu|vijaypur|samba)\b",
     "https://www.aiimsjammu.edu.in/open-jobs-new/", ("184120",)),
    ("AIIMS Raipur", "Chhattisgarh", "Raipur", AIIMS, r"\b(?:aiims|medical sciences)[ ,.-]+raipur\b|\btatibandh\b",
     "https://www.aiimsraipur.edu.in/user/contact.php", ("492099",)),
    ("National Cancer Institute, AIIMS Jhajjar", "Haryana", "Jhajjar",
     r"\b(?:national cancer institute|nci[ -]+aiims|aiims[ -]+nci)\b",
     r"\b(?:badsa|jhajjar)\b",
     "https://aiims.edu/images/pdf/tender/GeM-Bidding-7175758.pdf", ("124105",)),
    ("PGIMER Chandigarh", "Chandigarh", None, PGIMER, r"\bsector[ -]*12\b",
     "https://pgimer.edu.in/PGIMER_PORTAL/PGIMERPORTAL/GlobalPages/JSP/Page_Data.jsp?dep_id=388", ("160012",)),
    ("Government Multi Specialty Hospital Sector 16", "Chandigarh", None, GMSH,
     r"\bsector[ -]*16\b|\bg\.?\s*m\.?\s*s\.?\s*h\.?[ -]*16\b", GMSH_REFERENCE, ()),
    ("HNB Base Teaching Hospital", "Uttarakhand", "Pauri Garhwal", HNB_BASE_HOSPITAL,
     r"\bsrinagar[ ,.-]+(?:pauri[ ,.-]+)?garhwal\b", HNB_HOSPITAL_REFERENCE, ()),
    ("ESIC Hospital Kala Amb", "Himachal Pradesh", "Sirmaur", r"\besic\b",
     r"\bkala amb\b", "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2132375&lang=2&reg=48", ()),
) + PUNJAB_HARYANA_CAMPUSES
LOCALITY_REFERENCES = (
    ("Punjab", "Rupnagar", r"\bnangal township\b", "https://bbmb.gov.in/citizen-charter.htm"),
    ("Punjab", "Sahibzada Ajit Singh Nagar", r"new[ -]+chandigarh|mullanpur garibdass?",
     "https://www.gmada.gov.in/en/development-plans"),
    ("Jammu and Kashmir", "Baramulla", r"baramulla", "https://baramulla.nic.in/"),
    ("Assam", None, r"kamrup", "https://gad.assam.gov.in/about-us/divisions-0"),
    ("Punjab", "Sangrur", r"sangrur(?: city)?|ਸੰਗਰੂਰ|संगरूर", "https://sangrur.nic.in/about-district/"),
    ("Uttarakhand", "Pauri Garhwal", r"srinagar (?:pauri )?garhwal|श्रीनगर गढ़वाल",
     "https://pauri.nic.in/district-level-officers/"),
    ("Uttar Pradesh", "Prayagraj", r"allahabad|prayagraj", "https://prayagraj.nic.in/"),
    ("Uttar Pradesh", "Meerut", r"meerut", "https://meerut.nic.in/"),
    ("Puducherry", "Karaikal", r"karaikal", "https://karaikal.gov.in/contact-us/"),
    ("Andaman and Nicobar Islands", "South Andaman", r"\b(?:south andaman|port blair)\b",
     "https://southandaman.nic.in/tehsil/"),
    ("Rajasthan", "Sri Ganganagar", r"(?:sri ?)?ganganagar", "https://lsg.rajasthan.gov.in/pages/sm/department-page/142679/878"),
    ("Maharashtra", "Pune", r"pune(?: rural)?", "https://pune.gov.in/en/disaster-management/"),
    ("Maharashtra", "Nashik", r"nashik(?: rural)?", "https://nashik.gov.in/en/police-station-rural/"),
    ("West Bengal", "Darjeeling", r"darjeeling", "https://wb.gov.in/government-district-and-localgovt.aspx"),
    ("Telangana", "Ranga Reddy", r"ranga ?redd[yi]", "https://rangareddy.telangana.gov.in/"),
)
# Exact PINs published with an official delivery locality. Never infer a state from a PIN prefix.
POSTAL_DIRECTORY = "https://www.indiapost.gov.in/Financial/DOP_PDFFiles/PostOfficesOnline.pdf"
DELHI_HOSPITALS = "https://health.delhi.gov.in/health/delhi-government-hospitals"
CMSS_ADDRESSES = "https://www.cmss.gov.in/wp-content/uploads/2022/10/TED-3.pdf"
LUCKNOW_PINS = "https://lucknow.nic.in/std-pin-codes/"
HLL_ADDRESSES = "https://www.lifecarehll.com/contact"
REVIEWED_DELIVERY_PINS = {
    "180001": ("Jammu and Kashmir", "Jammu", "https://jammu.nic.in/std-pin-codes/"),
    "206122": ("Uttar Pradesh", "Auraiya", "https://auraiya.nic.in/std-pin-codes/"),
    "208010": ("Uttar Pradesh", "Kanpur", "https://esic.gov.in/attachments/recruitmentfile/Walk_In_Interview_On_21st_January_2026_For_Full_Time_And_Part_Time_Contractual_Specialist_And_Senior_Residents_03_Years_1767783528.pdf#page=1"),
    "209101": ("Uttar Pradesh", "Kanpur Dehat", "https://kanpurdehat.nic.in/std-pin-codes/"),
    "271801": ("Uttar Pradesh", "Bahraich", POSTAL_DIRECTORY + "#page=55"),
    "273012": ("Uttar Pradesh", "Gorakhpur", POSTAL_DIRECTORY + "#page=56"),
    "302006": ("Rajasthan", "Jaipur", "https://esic.gov.in/Publications/esimedicalbenefits151112.pdf#page=32"),
    "361305": ("Gujarat", "Devbhumi Dwarka", "https://devbhumidwarka.nic.in/divisions/revenue/"),
    "380016": ("Gujarat", "Ahmedabad", "https://beta.guts.ac.in/colleges/ikdrc-its"),
    "382028": ("Gujarat", "Gandhinagar", "https://gecg28.ac.in/uploads/news/2025-05-0617465174971746517497_18cf0e92dd9a0f476.pdf#page=1"),
    "387002": ("Gujarat", "Kheda", "https://kheda.nic.in/std-pin-codes/"),
    "462020": ("Madhya Pradesh", "Bhopal", "https://www.indiascienceandtechnology.gov.in/allstinstitutions/all-india-institute-medical-sciences-aiims-bhopal?language=en"),
    "486889": ("Madhya Pradesh", "Singrauli", "https://singrauli.nic.in/en/std-pin-codes/"),
    "641105": ("Tamil Nadu", "Coimbatore", "https://uat.indiapost.gov.in/Financial/DOP_PDFFiles/imtListMOneyGram.pdf#page=112"),
    "673008": ("Kerala", "Kozhikode", "https://www.govtmedicalcollegekozhikode.ac.in/institution/medical-college"),
    "689699": ("Kerala", "Pathanamthitta", "https://health.kerala.gov.in/assets/backend/uploads/Galleryitem/1774070640719916785.pdf#page=146"),
    "700104": ("West Bengal", "South 24 Parganas", "https://esic.gov.in/attachments/rtifile/7378be19207a9677bd0277feee570cef.pdf#page=1"),
}
DELIVERY_PINS = {
    **REVIEWED_DELIVERY_PINS,
    "110029": ("Delhi", None, "https://vmmc-sjh.mohfw.gov.in/vmmc-safdarjung-hospital"),
    "110085": ("Delhi", None, DELHI_HOSPITALS),
    "110091": ("Delhi", None, DELHI_HOSPITALS),
    "160002": ("Chandigarh", None, "https://esic.gov.in/attachments/tenderfile/e68ab404a8b6904ad424004c67ce4238.pdf#page=4"),
    "160015": ("Chandigarh", None, "https://chandigarhdistrict.nic.in/about-district/std-pin-codes/"),
    "573116": ("Karnataka", "Hassan", "https://hassan.nic.in/en/std-pin-codes/"),
    "181134": ("Jammu and Kashmir", "Samba", "https://www.aiimsjammu.edu.in/wp-content/uploads/2026/11/GeM-Bidding-10094986.pdf"),
    "181141": ("Jammu and Kashmir", "Samba", "https://samba.gov.in/public-utility-category/tehsil/"),
    "190010": ("Jammu and Kashmir", "Srinagar", "https://srinagar.gov.in/public-utility-category/colleges/"),
    "190011": ("Jammu and Kashmir", "Srinagar", "https://srinagar.gov.in/public-utility-category/hospitals/"),
    "190018": ("Jammu and Kashmir", "Srinagar", "https://srinagar.gov.in/public-utility-category/hospitals/"),
    "193103": ("Jammu and Kashmir", "Baramulla", "https://baramulla.nic.in/public-utility-category/hospitals/"),
    "201307": ("Uttar Pradesh", None, "https://lifecarehll.com/file/download/reference/f3144cefe89a60d6a1afaf7859c5076bhYaDgg"),
    "201310": ("Uttar Pradesh", "Gautam Buddha Nagar", "https://www.gims.ac.in/contact-us.html"),
    "202002": ("Uttar Pradesh", "Aligarh", "https://www.amu.ac.in/about-us/contact-amu"),
    "203001": ("Uttar Pradesh", "Bulandshahr", "https://nhm.up.gov.in/assets/site-files/Programmes/Functional%20HDUs.pdf"),
    "221005": ("Uttar Pradesh", "Varanasi", "https://varanasi.nic.in/public-utility-category/universities/"),
    "226001": ("Uttar Pradesh", "Lucknow", LUCKNOW_PINS),
    "226003": ("Uttar Pradesh", "Lucknow", LUCKNOW_PINS),
    "226010": ("Uttar Pradesh", "Lucknow", LUCKNOW_PINS),
    "226014": ("Uttar Pradesh", "Lucknow", "https://www.sgpgims.org.in/Home/NC_Contact.html"),
    "241001": ("Uttar Pradesh", "Hardoi", "https://prgi.gov.in/registration-title-details-data/12346859-c6a4-11ef-9afb-42010a970202"),
    "246174": ("Uttarakhand", "Pauri Garhwal", "https://pauri.nic.in/std-pin-codes/"),
    "246178": ("Uttarakhand", "Pauri Garhwal", "https://cdnbbsr.s3waas.gov.in/s3e0f7a4d0ef9b84b83b693bbf3feb8e6e/uploads/2025/10/202510041525989729.pdf"),
    "250004": ("Uttar Pradesh", "Meerut", "https://nhm.up.gov.in/uploads/5962957126046920.pdf"),
    "263148": ("Uttarakhand", "Udham Singh Nagar", KICHHA_REFERENCE),
    "273008": ("Uttar Pradesh", "Gorakhpur", "https://aiimsgorakhpur.edu.in/"),
    "274304": ("Uttar Pradesh", "Kushinagar", "https://kushinagar.nic.in/public-utility-category/hospitals/"),
    "342005": ("Rajasthan", "Jodhpur", "https://aiimsjodhpur.edu.in/residents_rec/result/JR%20SELECTED%20LIST%20%282022%29-19222.pdf"),
    "380005": ("Gujarat", "Ahmedabad", "https://ongcindia.com/en/web/eng/about-ongc/contact-us-1"),
    "380060": ("Gujarat", "Ahmedabad", "https://gil.gujarat.gov.in/tendercms/TenderDocs/202591715168523.pdf"),
    "382330": ("Gujarat", "Ahmedabad", "https://gil.gujarat.gov.in/tendercms/TenderDocs/202534154057848.pdf"),
    "384001": ("Gujarat", "Mahesana", "https://mahesana.nic.in/std-pin-codes/"),
    "384265": ("Gujarat", "Patan", CMSS_ADDRESSES),
    "389115": ("Gujarat", "Panchmahal", CMSS_ADDRESSES),
    "390017": ("Gujarat", "Vadodara", "https://cdnbbsr.s3waas.gov.in/s3e0f7a4d0ef9b84b83b693bbf3feb8e6e/uploads/2026/02/20260216441858119.pdf"),
    "395003": ("Gujarat", "Surat", "https://www.suratmunicipal.gov.in/thecity/authorities"),
    "400094": ("Maharashtra", "Mumbai", "https://www.barc.gov.in/careers/vacancy532.pdf"),
    "410210": ("Maharashtra", None, "https://actrec.gov.in/governing-council"),
    "451551": ("Madhya Pradesh", "Barwani", "https://barwani.nic.in/en/std-pin-codes/"),
    "486890": ("Madhya Pradesh", "Singrauli", "https://cdnbbsr.s3waas.gov.in/s33dd13c7093362886b8ce5923426fdad4/uploads/2025/08/202508191489509449.pdf"),
    "492001": ("Chhattisgarh", "Raipur", "https://raipur.gov.in/en/std-code-and-zip-code-2/"),
    "492099": ("Chhattisgarh", "Raipur", "https://www.aiimsraipur.edu.in/user/contactofcollegenursing.php"),
    "494111": ("Chhattisgarh", "Sukma", "https://sukma.gov.in/en/public-utility-category/hospitals/"),
    "494776": ("Chhattisgarh", "Kanker", POSTAL_DIRECTORY),
    "521102": ("Andhra Pradesh", None, POSTAL_DIRECTORY),
    "522503": ("Andhra Pradesh", "Guntur", "https://www.aiimsmangalagiri.edu.in/"),
    "571201": ("Karnataka", "Kodagu", "https://kodagu.nic.in/en/public-utility/district-hospital/"),
    "581400": ("Karnataka", "Uttara Kannada", "https://www.npcil.nic.in/WriteReadData/EOI/Addendum_EOI_Belgaum_24072026_01.pdf"),
    "584101": ("Karnataka", "Raichur", "https://raichur.nic.in/en/std-pin-codes/"),
    "603102": ("Tamil Nadu", "Chengalpattu", "https://www.igcar.gov.in/rti_info1.html"),
    "609602": ("Puducherry", "Karaikal", "https://karaikal.gov.in/contact-us/"),
    "628004": ("Tamil Nadu", None, "https://trichycustomszone.gov.in/contact-us.html"),
    "683556": ("Kerala", "Ernakulam", HLL_ADDRESSES),
    "689711": ("Kerala", "Pathanamthitta", "https://sametham.kite.kerala.gov.in/38063"),
    "695011": ("Kerala", "Thiruvananthapuram", "https://sctimst.ac.in/about%20sctimst/Right%20to%20Information/"),
    "695012": ("Kerala", "Thiruvananthapuram", HLL_ADDRESSES),
    "700043": ("West Bengal", "Kolkata", "https://ser.indianrailways.gov.in/ministry/our-department/preview/421"),
    "700091": ("West Bengal", None, "https://www.wbmsc.gov.in/contact_us.php"),
    "700097": ("West Bengal", None, "https://www.esic.gov.in/attachments/tenderfile/Annexure-07-Location-Address.pdf"),
    "781022": ("Assam", None, "https://esic.gov.in/attachments/tenderfile/136b29a8f77892d26b0d41df0445e54d.pdf"),
    "781101": ("Assam", None, "https://www.aiimsguwahati.ac.in/page/contact"),
    "793018": ("Meghalaya", "Shillong", "https://neigrihms.gov.in/contact.html"),
    "803213": ("Bihar", "Patna", "https://ntpctender.ntpc.co.in/NITDetails/NITs/2099"),
    "834009": ("Jharkhand", "Ranchi", "https://rimsranchi.ac.in/contact.php"),
    "834010": ("Jharkhand", "Ranchi", "https://jmhidpcl.jharkhand.gov.in/aboutus.php"),
    "835210": ("Jharkhand", None, "https://khunti.nic.in/service/revenue/"),
    "854105": ("Bihar", "Katihar", "https://nfr.indianrailways.gov.in/uploads/files/1750227194865-FC.pdf"),
}
# Some notices omit the town or abbreviate the institution. Require the exact
# destination PIN and its named campus before attributing a delivery to that campus.
INSTITUTIONS_BY_DELIVERY_PIN = {
    "160015": ("Government Multi Specialty Hospital Sector 16", GMSH, GMSH_REFERENCE),
    "181134": ("AIIMS Jammu", r"\b(?:aiims|all india institute of medical sciences?)[ ,.\-]+vijaypur\b",
               "https://www.aiimsjammu.edu.in/address-2/"),
    "181141": ("Community Health Centre Ramgarh", r"\b(?:community health centre|chc)[ ,.-]+ramgarh\b",
               "https://samba.gov.in/health-dept/"),
    "193103": ("Government Medical College and Associated Hospital Baramulla",
               r"\bgovernment medical college\s+(?:and|&)\s+associated hospital[ ,.-]+kanth? ?bagh[ ,.-]+baramulla\b",
               "https://mcc.admissions.nic.in/Applicant/Handler/ViewInstituteProfileDetailsDynamic.ashx?InstituteId=700761&boardId=140012621"),
    "221005": ("Institute of Medical Sciences, Banaras Hindu University",
               r"\b(?:institute of medical sciences|ims)[ ,.\-]+(?:banaras hindu university|bhu)\b",
               "https://www.bhu.ac.in/Images/files/MANUAL-4%20%282025-2026%29.pdf"),
    "246174": ("HNB Base Teaching Hospital", HNB_BASE_HOSPITAL, HNB_HOSPITAL_REFERENCE),
    "263148": ("AIIMS Satellite Centre Kichha", AIIMS + r"[ ,.\-]+satellite cent(?:re|er)\b", KICHHA_REFERENCE),
}
PIN_REFERENCE_OVERRIDES = {
    "174037": "https://www.aiimsbilaspur.edu.in/contact-us/",
    "184120": "https://samba.gov.in/public-utility/tehsil-vijaypur/",
}
PIN_CODE = re.compile(r"(?<![\w+])(?:pin(?:[ -]?code)?)?([1-9]\d{2})[ \u00a0]?(\d{3})(?!\w)", re.I)
CONTACT_SUFFIX = re.compile(r"\b(?:contact|mobile|phone)(?: no\.?| number)?\s*[: -]+[+\d][\d -]+$", re.I)


@dataclass(frozen=True)
class DeliveryGeography:
    status: str
    reason: str
    region_key: str | None = None
    state: str | None = None
    district: str | None = None
    pin_code: str | None = None
    institution: str | None = None
    reference_url: str | None = None


def address_text(value):
    return " ".join(value.casefold().split()).replace("–", "-").replace("—", "-")


def classify_delivery(address, office=""):
    """Classify one consignee address; a separate buyer office has no geographic weight."""
    address = re.sub(r"^\s*\*{3,}\s*", "", address)
    address = CONTACT_SUFFIX.sub("", address).strip()
    clean = address_text(address)
    codes = list(dict.fromkeys("".join(code) for code in PIN_CODE.findall(clean)))
    pin = codes[0] if len(codes) == 1 else None
    city_text = PIN_CODE.sub("", clean)
    parts = [
        re.sub(r"\b(?:pin(?: ?code)?|postal code)\b\.?[: -]*$", "", part).strip(" .:-()")
        for part in re.split(r"[,;|\n()]|\s+(?:/|or|and/or)\s+", PIN_CODE.sub("", address.casefold()))
    ]
    parts = [address_text(part) for part in parts if part and address_text(part) != "india"]
    matches = []
    for names, url in ((STATE_NAMES, STATE_DIRECTORY), (HINDI_STATE_NAMES, HINDI_STATE_DIRECTORY)):
        for spelling, state in names.items():
            # New Chandigarh is a separate Punjab locality named in contracts.
            prefix = r"(?<!new )(?<!new-)\b" if spelling == "chandigarh" else r"\b"
            if spelling in parts or (parts and re.search(prefix + re.escape(spelling) + r"$", parts[-1])):
                matches.append((state, None, None, url, "State or union territory named in the delivery address."))

    for state, (url, names) in DISTRICTS.items():
        for district in names.split("|"):
            spelling = district.casefold()
            if district == "Rajauri":
                spelling = r"raja(?:u|o)ri"
            else:
                spelling = re.escape(spelling)
            explicit = re.search(r"\b(?:dist(?:rict|t)?\.?\s*[: -]+)" + spelling + r"\b", city_text)
            if not explicit and not any(re.fullmatch(spelling + r"(?: city)?", part) for part in parts):
                continue
            if district in AMBIGUOUS_DISTRICTS and not any(match[0] == state for match in matches):
                continue
            matches.append((state, district, None, url, "District named in the delivery address."))

    locality_parts = parts + [first + " " + second for first, second in zip(parts, parts[1:])]
    for state, district, locality, url in LOCALITY_REFERENCES:
        if any(re.fullmatch(locality, part) for part in locality_parts):
            matches.append((state, district, None, url, "Delivery locality is listed by its official authority."))

    if codes and all(code in DELIVERY_PINS for code in codes):
        postal_matches = [DELIVERY_PINS[code] for code in codes]
        districts = {district for _, district, _ in postal_matches}
        for state, district, url in postal_matches:
            matches.append((state, district if len(districts) == 1 else None, None, url,
                            "Exact delivery PIN matches an officially published locality."))
        if pin in INSTITUTIONS_BY_DELIVERY_PIN:
            name, identity, url = INSTITUTIONS_BY_DELIVERY_PIN[pin]
            if re.search(identity, clean):
                state, district, _ = DELIVERY_PINS[pin]
                matches.append((state, district, name, url, "Delivery PIN and institution match the published campus address."))

    for name, state, district, identity, locality, url, pins in CAMPUS_REFERENCES:
        if re.search(identity, clean) and re.search(locality, city_text):
            matches.append((state, district, name, url, "Delivery address identifies an officially documented campus."))
        elif pin in pins and re.search(r"(?:^" + pin + r"\s*,|\bpin(?: ?code)?\s*[: -]*" + pin + r"\b)", clean):
            matches.append((state, district, None, PIN_REFERENCE_OVERRIDES.get(pin, url),
                            "Delivery PIN matches a PIN published for this locality."))

    abbreviation_states = {
        state for alias, state in STATE_ABBREVIATIONS.items()
        if any(re.fullmatch(r"(?:(?:state|utof):?)?" + re.escape(alias), re.sub(r"[ .]", "", part)) for part in parts)
    }
    if not matches:
        reason = (
            "A state abbreviation needs independent delivery locality evidence."
            if abbreviation_states else "No supported state, district, institution or PIN is explicit in the delivery address."
        )
        return DeliveryGeography("unknown", reason, pin_code=pin)
    states = {match[0] for match in matches}
    if len(states | abbreviation_states) > 1:
        return DeliveryGeography("unknown", "Delivery address contains conflicting geographic indicators.", pin_code=pin)
    state, district, institution, url, reason = max(matches, key=lambda match: (bool(match[2]), bool(match[1])))
    region = TARGET_STATES.get(state)
    return DeliveryGeography("verified" if region else "outside", reason, region, state, district, pin, institution, url)
