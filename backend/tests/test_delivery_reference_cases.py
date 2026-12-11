import pytest

from critical_app.delivery_geography import classify_delivery


@pytest.mark.parametrize(("address", "state", "district", "pin", "institution"), [
    ("221005,Institute of Medical Sciences Banaras Hindu University",
     "Uttar Pradesh", "Varanasi", "221005", "Institute of Medical Sciences, Banaras Hindu University"),
    ("IMS, BHU, PIN Code221 005",
     "Uttar Pradesh", "Varanasi", "221005", "Institute of Medical Sciences, Banaras Hindu University"),
    ("584101,District Health and Family Welfare Office, Ek Minar Road, Raichur",
     "Karnataka", "Raichur", "584101", None),
    ("492001,Jail Road, Pt. J.N.M Medical College, Raipur",
     "Chhattisgarh", "Raipur", "492001", None),
    ("181134,All India Institute Of Medical Science, Vijaypur, Jammu, 181134",
     "Jammu and Kashmir", "Samba", "181134", "AIIMS Jammu"),
    ("181141,BMO Office , Community Health Centre Ramgarh",
     "Jammu and Kashmir", "Samba", "181141", "Community Health Centre Ramgarh"),
    ("193103,Government Medical College & Associated Hospital Kantbagh Baramulla",
     "Jammu and Kashmir", "Baramulla", "193103", "Government Medical College and Associated Hospital Baramulla"),
    ("***********Baramulla", "Jammu and Kashmir", "Baramulla", None, None),
    ("***********Kamrup", "Assam", None, None, None),
    ("Department of Trauma & Emergency AIIMS Raipur", "Chhattisgarh", "Raipur", None, "AIIMS Raipur"),
    ("Department of Pulmonary Medicine at AIIMS Raipur", "Chhattisgarh", "Raipur", None, "AIIMS Raipur"),
    ("221005, Central Store", "Uttar Pradesh", "Varanasi", "221005", None),
    ("181134, Drug Store", "Jammu and Kashmir", "Samba", "181134", None),
])
def test_named_delivery_or_exact_pin(address, state, district, pin, institution):
    result = classify_delivery(address)
    assert (result.state, result.district, result.pin_code, result.institution) == (state, district, pin, institution)
    assert result.status == ("verified" if state == "Jammu and Kashmir" else "outside")
    assert result.reference_url.startswith("https://")


@pytest.mark.parametrize(("address", "state"), [
    ("700043,11, Garden Reach Road, SE Railway, Kolkata", "West Bengal"),
    ("803213,GSTIN: 10AAACN0255D2ZC NTPC Stores Barh Super Thermal Power Project P.O. BARH PATNA 803213", "Bihar"),
    ("835210,AT-NEW COLLECTORATE BUILDING GROUND FLOOR, ROOM NO. 1 CHAIBASA ROAD, KHUNTI", "Jharkhand"),
    ("380005,MM DEPARTMENT, WESTERN SECTOR COLONY, BEHIND ONGC DISPENSERY, ONGC CHANDKHEDA", "Gujarat"),
    ("695012,HLL LIFECARE LTD, HLL BHAVAN, POOJAPURA, THIRUVANANTHAPURAM", "Kerala"),
    ("683556,HLL Lifecare Ltd, Irapuram Factory, Plot No. 1 & 2, Rubber Park", "Kerala"),
    ("451551,Civil Surgeon Store T.B.Compound Barwani", "Madhya Pradesh"),
])
def test_observed_outside_delivery_has_an_official_reference(address, state):
    geography = classify_delivery(address)
    assert (geography.status, geography.state) == ("outside", state)
    assert geography.reference_url.startswith("https://")


@pytest.mark.parametrize(("address", "region", "institution"), [
    ("Defibrillator Receiving Store, New Chandigarh", "punjab", None),
    ("Hospital, New-Chandigarh, Punjab", "punjab", None),
    ("Hospital, Mullanpur Garibdass", "punjab", None),
    ("Government Multi Speciality Hospital, Sector-16", "chandigarh",
     "Government Multi Specialty Hospital Sector 16"),
    ("G.M.S.H., 160015", "chandigarh", "Government Multi Specialty Hospital Sector 16"),
    ("HNB Govt Base Teaching Hospital, Srinagar Garhwal", "uttarakhand", "HNB Base Teaching Hospital"),
    ("H.N.B. Base Hospital, Srinagar, PIN 246174", "uttarakhand", "HNB Base Teaching Hospital"),
    ("Hemwati Nandan Bahuguna Medical University, Srinagar, PIN 246174", "uttarakhand", None),
    ("263148, AIIMS Kichcha", "uttarakhand", "AIIMS Satellite Centre Kichha"),
    ("263148, AIIMS Satellite Centre", "uttarakhand", "AIIMS Satellite Centre Kichha"),
    ("263148, District Stores", "uttarakhand", None),
    ("249203, Central Store, AIIMS Rishikesh", "uttarakhand", "AIIMS Rishikesh"),
])
def test_regional_contract_addresses_resolve_the_documented_destination(address, region, institution):
    result = classify_delivery(address, office="AIIMS Rishikesh, Dehradun")
    assert (result.status, result.region_key, result.institution) == ("verified", region, institution)


@pytest.mark.parametrize("address", [
    "Receiving Store", "Quan", "Store, Raipur", "IMS, BHU",
    "Warehouse, stock number R221005B", "Warehouse, stock number RA584101",
    "Warehouse, PIN 584199", "Institute of Medical Sciences Banaras Hindu University, Punjab, 221005",
    "181134, All India Institute Of Medical Science, Vijaypur, Karnataka",
    "Community Health Centre Ramgarh", "Road to Baramulla", "Kantbagh Road",
    "221005, Pharmacy, 190018",
    "Hospital, New Chandigarh, Chandigarh", "GMSH Sector 16, New Chandigarh",
    "HNB Base Hospital, Srinagar", "HNB Base Hospital, Srinagar Garhwal, 190011",
])
def test_unsupported_or_conflicting_delivery_stays_unknown(address):
    result = classify_delivery(address, office="AIIMS Vijaypur, Jammu 181134")
    assert result.status == "unknown"
    assert result.institution is None
    assert result.region_key is None
