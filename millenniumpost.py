from bs4 import BeautifulSoup
import requests
import os
from datetime import date
from hectalogging import log, setup_logging
from pdf2image import convert_from_bytes
from extract import upload_to_s3
from config import Config
from dboperations import insert_notice_url
from catalogue import cleanup_files, is_sarfaesi_page
config=Config()


bucket = "hecta-website"
paper = "Millennium Post"
download_folder = config.get_key('TMP_DIR')
os.makedirs(download_folder, exist_ok=True)


EPAPER_URL = "https://www.millenniumpost.in/epaper/"

def get_latest_epaper_ids():
    city_ids = {}
    try:
        response = requests.get(EPAPER_URL)
        soup = BeautifulSoup(response.text, 'html.parser')

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "epaper/pdf/" in href:
                parts = href.strip("/").split("/")
                if len(parts) >= 6:
                    city = parts[3].capitalize()
                    epaper_id = parts[-1]
                    city_ids[city] = epaper_id

        log("INFO",f" Found ePaper IDs: {city_ids}")
        return city_ids
    except Exception as e:
        log("ERROR",f" Error scraping ePaper page: {e}")
        return {}

def download_pdf(city_name: str, epaper_id: str):
    should_download_fullpaper = False
    url = f"https://www.millenniumpost.in/content/servlet/RDESController?command=rdm.ServletDownloadEPaper&sessionId=RDWEBKJRLYKW36V6OLPDMHP3TBHH9WUOJ9NZ5&app=rdes&partner=mpost&type=20&epaperId={epaper_id}&pageNo=all"
   
    try:
        response = requests.get(url)
        if response.status_code == 200:
            pdf_bytes = response.content
            images = convert_from_bytes(pdf_bytes, dpi=180, grayscale=True)
            for page_index, image in enumerate(images):
                try:
                    if is_sarfaesi_page(image):
                        should_download_fullpaper = True
                        output_filename = f"MP_{city_name}_page{page_index+1}_{date.today()}.png"
                        output_path = os.path.join(download_folder, output_filename)
                        image.save(output_path, "PNG")
                        upload_to_s3(
                                    file_name=output_path,
                                    bucket="hecta-website",
                                    object_name=f"raw_notice/{output_filename}"
                                )
                        # log("INFO",f"MP_{city_name}_page_{page_index+1} Uploaded successfully in S3.")
                        url_s3 = f"https://{bucket}.s3.ap-south-1.amazonaws.com/raw_notice/{output_filename}"
                        insert_notice_url(page_index+1, url_s3, city_name, paper)
                        cleanup_files(download_folder, [output_filename])
                    else:
                        log("INFO",f"{paper}_Page {page_index+1} _{city_name}_ skipped: keyword not found")
                except Exception as e:
                    log("ERROR",f"{paper}_{city_name}_ Page {page_index+1} - {e}")

            if should_download_fullpaper:
                pdf_filename = f"MP_Fullpaper_{city_name}_{date.today()}.pdf"
                pdf_path = os.path.join(download_folder, pdf_filename)
                with open(pdf_path, 'wb') as f:
                    f.write(response.content)
                try:
                    upload_to_s3(
                        file_name=pdf_path,
                        bucket="hecta-website",
                        object_name=f"full_newspaper/{pdf_filename}"
                    )
                    cleanup_files(download_folder, [pdf_filename])
                except Exception as e:
                        log("ERROR",f"MP Fullpaper Upload failed: {str(e)}")

    except Exception as e:
        log("ERROR",f" Error downloading PDF for {city}: {e}")
        return None



if __name__ == "__main__":
    latest_ids = get_latest_epaper_ids()
    for city in ["Kolkata", "Delhi"]:
        if city in latest_ids:
            log("INFO",f"Processing {city}...")
            download_pdf(city, latest_ids[city])
        else:
            log("ERROR",f"No ePaper ID found for {city}")
