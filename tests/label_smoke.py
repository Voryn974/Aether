"""Read synthetic photos with the actual bundled OCR engine through the desktop."""

import sys
from pathlib import Path

from tests.desktop_case import desktop_case

PHOTO = """
(async()=>{
 const canvas=document.createElement("canvas");
 canvas.width=1200;
 canvas.height=1350;
 const c=canvas.getContext("2d");
 c.fillStyle="white";
 c.fillRect(0,0,1200,1350);
 c.fillStyle="black";
 c.strokeStyle="black";
 c.lineWidth=6;
 c.strokeRect(20,20,1160,1310);
 const lines=["Nutrition Facts","2 servings per container","Serving size 1 bar (45 g)","Amount per serving","Calories 210","Total Fat 8 g","Saturated Fat 2 g","Total Carbohydrate 26 g","Dietary Fiber 3 g","Protein 9 g"];
 lines.forEach((line,i)=>{
   c.font=(i===0||i===4?"bold 90px":"68px")+" sans-serif";
   c.fillText(line,62,143+i*122);
 });
 const blob=await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
 const file=new File([blob],"nutrition.png",{type:"image/png"});
 const el=document.getElementById("label-file");
 const dt=new DataTransfer();
 dt.items.add(file);
 el.files=dt.files;
 el.dispatchEvent(new Event("change"));
})()
"""


def main(folder=None):
    with desktop_case(capture_dir=folder, isolated=True) as ui:
        j, c, w, t = ui.js, ui.click, ui.wait, ui.by_text
        c("#rail [data-screen=food]")
        t("Scan label")
        w("document.getElementById('label-name')")
        ui.write("#label-name", "Oat and almond bar")
        j(PHOTO)
        w(
            "document.querySelector('.label-stage canvas') && !document.querySelector('#label-read').disabled",
            15,
        )
        c("#label-read")
        w("document.getElementById('label-kcal') || document.querySelector('.label-raw').open", 45)
        print(j("document.getElementById('label-text').value"))
        print(j("document.getElementById('dialogbody').innerText"))
        for key, value in {"kcal": 210, "protein": 9, "carbs": 26, "fat": 8}.items():
            assert j(f"document.getElementById('label-{key}')?.valueAsNumber") == value
        ui.capture("label-read")
        t("Whole package · 2 servings")
        w("document.querySelector('#label-totals').innerText.includes('420 kcal')")
        ui.write("#label-protein", 10)
        c("#label-next")
        w("document.querySelector('#confirm-food')")
        assert j("document.querySelector('[data-nutrient=protein]').valueAsNumber") == 20
        assert j("document.querySelector('[data-nutrient=kcal]').valueAsNumber") == 420
        t("Back")
        c("#label-next")
        c("#confirm-food")
        w("!document.getElementById('dialog').open")
        ui.capture("label-logged")
        day = j("new Date().toLocaleDateString('sv-SE')")
        records = ui.app.planner.read(day, day)["entries"]
        assert len(records) == 1 and records[0]["protein"] == 20
        assert "Total Carbohydrate" not in str(records)
        assert "nutrition.png" not in str(records)
        t("Scan label")
        w("document.getElementById('label-name')")
        j("document.querySelector('.label-raw').open=true")
        ui.write("#label-text", "Energy 518 kJ / 124 kcal per 100g\nProtein 5.5 g\nTotal fat 3 g")
        t("Use label text")
        w("document.getElementById('label-carbs')")
        assert j("document.querySelector('#label-next').disabled")
        assert j("document.querySelector('#label-carbs').value") == ""
        ui.write("#label-carbs", "19")
        w("!document.querySelector('#label-next').disabled")
        c("#close")
        assert ui.app.planner.read(day, day)["entries"] == records
        print(
            "Local label photo, OCR, correction, whole-package scaling and missing values passed."
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
