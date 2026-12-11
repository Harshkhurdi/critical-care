"""Seed the initial official portal registry without resetting observation status."""

import os

import psycopg

LISTING_URL = "https://www.aiimsjammu.edu.in/tenders-new/"
SOURCES = (
    ("gem", "GeM All Bids", None, "https://bidplus.gem.gov.in/all-bids"),
    ("gem-global", "GeM Global Tender Enquiry", None, "https://bidplus-global.gem.gov.in/"),
    ("cppp", "Central Public Procurement Portal", None, "https://eprocure.gov.in/eprocure/app"),
    ("cppp-epublish", "CPPP ePublishing", None, "https://eprocure.gov.in/epublish/app"),
    ("hll", "HLL Lifecare", None, "https://www.lifecarehll.com/tender"),
    ("hites", "HITES", None, "https://hllhites.com/tenders/tender"),
    ("icmr", "Indian Council of Medical Research", None, "https://www.icmr.gov.in/tenders"),
    ("punjab-eproc", "Punjab eProcurement", "punjab", "https://eproc.punjab.gov.in/nicgep/app"),
    ("chandigarh-etenders", "Chandigarh eTenders", "chandigarh", "https://etenders.chd.nic.in/nicgep/app"),
    ("hp-etenders", "Himachal Pradesh eTenders", "himachal-pradesh", "https://hptenders.gov.in/nicgep/app"),
    ("jk-etenders", "Jammu and Kashmir eTenders", "jammu-and-kashmir", "https://jktenders.gov.in/nicgep/app"),
    ("haryana-etenders", "Haryana eTenders", "haryana", "https://etenders.hry.nic.in/nicgep/app"),
    ("uttarakhand-etenders", "Uttarakhand eTenders", "uttarakhand", "https://uktenders.gov.in/nicgep/app"),
    ("aiims-jammu", "AIIMS Jammu", "jammu-and-kashmir", LISTING_URL),
    ("aiims-bathinda", "AIIMS Bathinda", "punjab", "https://aiimsbathinda.edu.in/ProcurementTypes.aspx"),
    ("gmc-amritsar", "Government Medical College Amritsar", "punjab", "https://www.gmc.edu.in/notices"),
    ("gmc-baramulla", "Government Medical College Baramulla", "jammu-and-kashmir", "https://www.gmcbaramulla.ac.in/notifications"),
    ("gmc-kathua", "Government Medical College Kathua", "jammu-and-kashmir", "https://gmckathua.in/tenders.php"),
    ("gmc-anantnag", "Government Medical College Anantnag", "jammu-and-kashmir", "https://gmcanantnag.ac.in/Home/AllNotifications"),
    ("gmc-srinagar", "Government Medical College Srinagar", "jammu-and-kashmir", "https://www.gmcs.ac.in/TendersPage.aspx?catid=m9y/Wpxt/lA%3D"),
    ("nhm-jk", "National Health Mission Jammu and Kashmir", "jammu-and-kashmir", "https://jknhm.com/tender.php"),
    ("gmc-patiala", "Government Medical College Patiala", "punjab", "https://tenders.gmcpatiala.edu.in/"),
    ("nhm-punjab", "National Health Mission, Punjab", "punjab", "https://nhm.punjab.gov.in/nhmwebsite/tender.php"),
    ("aiims-bilaspur", "AIIMS Bilaspur", "himachal-pradesh", "https://aiimsbilaspur.edu.in/index.php/procurement/tender/gem"),
    ("aiims-rishikesh", "AIIMS Rishikesh", "uttarakhand", "https://aiimsrishikesh.edu.in/a1_1/?page_id=2525"),
    ("kcgmc-karnal", "Kalpana Chawla Government Medical College, Karnal", "haryana", "https://kcgmc.edu.in/Tender/Tender"),
    ("jkmscl", "Jammu and Kashmir Medical Supplies Corporation Limited", "jammu-and-kashmir", "https://www.jkmsclbusiness.com/tender.php"),
    ("skims", "SKIMS Soura", "jammu-and-kashmir", "https://skims.ac.in/index.php/tenders.html"),
    ("hpmscl", "Himachal Pradesh Medical Services Corporation Limited", "himachal-pradesh", "https://hptenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page"),
    ("pgimer-chandigarh", "PGIMER Chandigarh", "chandigarh", "https://eprocure.gov.in/eprocure/app?page=FrontEndTendersByOrganisation&service=page"),
    ("igmc-shimla", "Indira Gandhi Medical College and Hospital, Shimla", "himachal-pradesh", "https://igmcshimla.edu.in/meta/meta_tender.jsp"),
    ("uhsr-rohtak", "University of Health Sciences, Rohtak", "haryana", "https://uhsr.ac.in/tenders"),
    ("hmscl", "Haryana Medical Services Corporation Limited", "haryana", "https://hmscl.org.in/Page.aspx?slug=equipment-instruments"),
    ("nhm-uttarakhand", "National Health Mission, Uttarakhand", "uttarakhand", "https://nhm.uk.gov.in/notice-category/tenders/"),
    ("uttarakhand-medical-education", "Department of Medical Education, Uttarakhand", "uttarakhand", "https://medicaleducation.uk.gov.in/tenders/"),
    ("uttarakhand-health", "Department of Medical Health and Family Welfare, Uttarakhand", "uttarakhand", "https://health.uk.gov.in/notice-category/tenders/"),
    ("gmc-doon", "Government Doon Medical College, Dehradun", "uttarakhand", "https://gdmcuk.com/tenders/"),
    ("rpgmc-tanda", "Dr. Rajendra Prasad Government Medical College, Tanda", "himachal-pradesh", "https://rpgmc.ac.in/tenders/"),
    ("gmc-chamba", "Government Medical College, Chamba", "himachal-pradesh", "https://gmcchamba.edu.in/tenders/"),
    ("gmc-hamirpur", "Dr. Radhakrishnan Government Medical College, Hamirpur", "himachal-pradesh", "https://www.rgmchamirpur.org/index.php"),
    ("gmc-nahan", "Dr. Yashwant Singh Parmar Government Medical College, Nahan", "himachal-pradesh", "https://hptenders.gov.in/nicgep/app?page=FrontEndTendersByOrganisation&service=page"),
    ("slbsgmch-nerchowk", "Shri Lal Bahadur Shastri Government Medical College and Hospital, Nerchowk", "himachal-pradesh", "https://slbsgmchmandi.com/noticeboard"),
    ("nhm-himachal", "National Health Mission, Himachal Pradesh", "himachal-pradesh", "https://nhm.hp.gov.in/tender"),
    ("haryana-medical-education", "Directorate of Medical Education and Research, Haryana", "haryana", "https://dmer.haryana.gov.in/site/Dmer/tender"),
    ("shkm-gmc", "SHKM Government Medical College, Nuh and GMC Narnaul notices", "haryana", "https://gmcmewat.ac.in/Tender"),
    ("bps-gmc", "Bhagat Phool Singh Government Medical College for Women, Khanpur Kalan", "haryana", "https://bpsgmckhanpur.ac.in/"),
    ("gmc-haldwani", "Government Medical College, Haldwani", "uttarakhand", "https://medicaleducation.uk.gov.in/gmc-haldwani/"),
    ("hnbumu", "Hemwati Nandan Bahuguna Uttarakhand Medical Education University", "uttarakhand", "https://hnbumu.ac.in/tenders.html"),
    ("gmc-almora", "Soban Singh Jeena Government Institute of Medical Science and Research, Almora", "uttarakhand", "https://ssjgimsralmora.org/tenders.html"),
    ("gmc-srinagar-garhwal", "Veer Chandra Singh Garhwali Government Institute of Medical Science and Research", "uttarakhand", "https://vcsgsrinagar.org/page/tendor"),
)
MANUAL_SOURCES = {
    "aiims-bathinda": "The institution's published policy requires permission for automated reuse. Direct access is available through the institution.",
    "hpmscl": "The official Himachal Pradesh eTenders organisation search requires CAPTCHA. The eTenders landing page separately provides a rolling sample.",
    "pgimer-chandigarh": "PGIMER requires prior permission for website links to its institutional portal. The official CPPP organisation search requires CAPTCHA.",
    "nhm-uttarakhand": "The current and archived listings displayed zero notices. The published policy requires permission for material reproduction.",
    "uttarakhand-medical-education": "The reviewed listing displayed two library procurement links. The published policy requires permission for material reproduction.",
    "uttarakhand-health": "The current and archived listings displayed zero notices. The published policy requires permission for material reproduction.",
    "gmc-doon": "The institutional tenders page displays Coming soon. Government Doon Medical College also publishes tenders through Uttarakhand eTenders.",
    "rpgmc-tanda": "The official site indexes tender notices. Repeated direct requests to the listing timed out during verification.",
    "gmc-hamirpur": "The district-linked institutional site returned a browser access challenge and its robots endpoint redirected. Use Himachal Pradesh eTenders to look up this authority manually.",
    "gmc-nahan": "The verified tender notices are published in Himachal Pradesh eTenders under the Directorate of Medical Education and Research. Use its manual organization workflow.",
    "slbsgmch-nerchowk": "The institutional site presented a TLS certificate the direct client could not validate. Use Himachal Pradesh eTenders to look up this authority manually.",
    "nhm-himachal": "The public tender and old-tender pages opened, but the identified direct client received HTTP 403 for robots.txt.",
    "haryana-medical-education": "The website's Copyright Policy requires permission to reproduce material. Its tender page links to Haryana eProcurement.",
    "bps-gmc": "The institutional Tender link timed out. Use the BPS Government Medical College Women Sonepat authority in Haryana eProcurement.",
    "gmc-haldwani": "The state directory confirms the college and its named legacy website. The college domains did not provide an accessible listing to the direct client. The college publishes in Uttarakhand eTenders.",
    "hnbumu": "The official public Tenders page showed No New Tender. Automated university coverage is unverified.",
    "gmc-almora": "The reviewed institutional listing displayed one library procurement. Additional college tenders are published through Uttarakhand eTenders.",
    "gmc-srinagar-garhwal": "The reviewed tender page displays an older procurement link to Uttarakhand eTenders and a canteen quotation. Automated institutional coverage is unverified.",
}


def connect():
    if not os.environ.get("PGHOST"):
        raise RuntimeError("Load scripts/local.sh first to select the private PostgreSQL instance.")
    return psycopg.connect(dbname="criticalcare")


def seed(connection):
    with connection.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO sources (key, name, region, url, detail)
            VALUES (%s, %s, %s, %s, 'Official portal registered. Ingestion has not been verified.')
            ON CONFLICT (key) DO UPDATE SET url = EXCLUDED.url
            WHERE sources.key <> 'aiims-jammu' AND sources.url <> EXCLUDED.url
            """,
            SOURCES,
        )
        cursor.executemany(
            "UPDATE sources SET status='manual_only', detail=%s WHERE key=%s AND status='unscanned'",
            [(detail, key) for key, detail in MANUAL_SOURCES.items()],
        )
        cursor.execute("""
            UPDATE sources SET status='unscanned',
                detail='Approved equipment rate contract connector configured. Original tender schedules and consignees require separate evidence.'
            WHERE key='hmscl' AND status IN ('manual_only','unscanned')
        """)
        cursor.execute("""
            UPDATE sources SET status='unscanned',
                detail='Public tender listing connector is configured. Ingestion has not been verified.'
            WHERE key='gmc-chamba' AND status='manual_only'
        """)
        cursor.execute("""
            UPDATE sources SET status='unscanned',
                detail='GeM ongoing bids. Each planned equipment search reads the first result page.'
            WHERE key='gem' AND status IN ('manual_only','unscanned')
        """)


if __name__ == "__main__":
    with connect() as connection:
        seed(connection)
