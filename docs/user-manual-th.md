# คู่มือใช้งาน SolarGlareAnalysis

โปรแกรมนี้ใช้คัดกรองแสงสะท้อนเบื้องต้น ไม่ใช่ใบรับรองความปลอดภัยหรือผลยืนยันตามมาตรฐาน ต้องตรวจสอบข้อมูลและให้ผู้เชี่ยวชาญประเมินเพิ่มเติม ดูรายละเอียดที่ [ข้อจำกัดและความพร้อมด้านความปลอดภัย](./safety-assessment-readiness.md)

## 1. เริ่มใช้งาน

1. ติดตั้ง Python 3.10 ขึ้นไปพร้อม `py` และ Node.js 20.19+ หรือ 22.12+ พร้อม npm โดยการติดตั้ง dependencies ครั้งแรกต้องใช้อินเทอร์เน็ต
2. เปิด `start-local.bat` จากโฟลเดอร์โปรเจกต์ รอให้หน้าต่าง backend และ frontend เปิดขึ้น แล้วเข้า <http://127.0.0.1:5173>
3. ตรวจว่าด้านบนแสดง **API connected** หากแผนที่พื้นหลังไม่ปรากฏ ให้ตรวจการเชื่อมต่ออินเทอร์เน็ตด้วย
4. เมื่อเลิกใช้งาน กด **Ctrl+C** ในหน้าต่างบริการทั้งสอง หรือปิดหน้าต่างเหล่านั้น โปรแกรมออกแบบมาสำหรับใช้งานบนเครื่อง ไม่ควรเปิด backend ให้เครือข่ายที่ไม่น่าเชื่อถือเข้าถึง

การติดตั้งแบบแยก terminal การตั้งค่า และวิธีแก้ปัญหาเพิ่มเติมอยู่ใน [Development and Usage Manual](./development-manual.md)

## 2. สร้าง study

1. เลือก **Download example** แล้ว **Load config** เพื่อเริ่มจากตัวอย่าง `Map_Ta_Phut_az098_t015` ปี 2025 ซึ่งมี PV 1 จุด receptor 64 จุด และ obstacle แบบ box 1 จุด หรือกำหนดค่าเองใน **Study settings** ได้แก่ พิกัด site, timezone, วันเวลา และบรรยากาศ ต้องตรวจสอบพิกัดและค่าทุก項ก่อนใช้ประเมินสถานที่จริง ตัวอย่างไม่ใช่ข้อมูลรับรองสถานที่จริง
2. เลือก **+ PV location** แล้วคลิกแผนที่เพื่อวางแผง จากนั้นเลือก **+ Receptor** แล้วคลิกเพื่อวางจุดรับแสง ต้องมีอย่างน้อยอย่างละหนึ่งจุด
3. คลิก marker หรือชื่อ PV/receptor เพื่อแก้ตำแหน่ง ขนาด ความสูง และค่าเฉพาะของแต่ละจุด footprint ของ PV จะแสดงเส้นแบ่งทุก sub-panel แต่ป้ายกำกับจะแสดงเฉพาะ `SP1` และ SP หมายเลขสุดท้าย ตรวจค่าให้ตรงกับสถานที่จริง ภาพพื้นหลังไม่ได้กำหนดระดับพื้นให้อัตโนมัติ
4. เลือก **Select / pan** หลังวางจุดเพื่อเลื่อนแผนที่โดยไม่เพิ่มจุดโดยไม่ตั้งใจ ช่วงเวลาคำนวณมีความละเอียดหนึ่งนาที และไม่รวมเวลาสิ้นสุด

ใน **Study settings** จะแสดง project, พิกัด site, site altitude, timezone และช่วงเวลาหลักไว้เสมอ ส่วนค่าบรรยากาศและค่าเริ่มต้น receptor อยู่ใน **Advanced settings** ซึ่งปิดไว้เป็นค่าเริ่มต้น คลิกหัวข้อเพื่อแสดงหรือซ่อน **Air temperature**, **Linke turbidity**, **Minimum DNI**, **Atmospheric attenuation**, **Visibility**, **Attenuation wavelength** และ **Default receptor height AGL** การเปิดหรือปิดแผงไม่เปลี่ยนค่าที่ตั้งไว้

ความสูง AGL คือความสูงเหนือพื้น ณ จุดนั้น ส่วน ground elevation เป็นระดับพื้นเทียบกับจุดอ้างอิงเฉพาะของการคำนวณ ควรใช้จุดอ้างอิงเดียวกันทุกวัตถุ ไม่ใช่ระดับเหนือทะเลโดยอัตโนมัติ

รายการ receptor และ PV แบ่งกลุ่มตามข้อความก่อนเครื่องหมาย `_` เช่น `east1_route_1` และ `east1_route_2` อยู่ในกลุ่ม `east1_*` สามารถแก้ความสูง AGL ทั้งกลุ่มได้พร้อมกัน บนแผนที่วง receptor มีสีขอบคงที่ตามกลุ่มและใช้สีต่างกันระหว่างกลุ่ม ส่วนสีภายในวงยังคงแสดงความเข้ม glare หรือระดับ risk เช่นเดิม การแบ่งกลุ่มนี้ใช้เพียงชื่อจุดเพื่อแสดงผล ไม่แก้ ID หรือข้อมูลใน `.sgap`

Glass type มี 2 แบบ: **Smooth glass** ใช้ Fresnel ที่ผิว air/glass ส่วน **Smooth glass with ARC** เพิ่มชั้น anti-reflection coating แบบ quarter-wave โดยหนาชั้นประมาณ `design wavelength / (4 × ARC index)` และคำนึงถึงการรบกวนระหว่างแสงสะท้อนจาก air/ARC และ ARC/substrate ค่า ARC index ตั้งต้นที่พอประมาณได้จากรากที่สองของ substrate index แต่ควรใช้ค่าจริงของผู้ผลิต ผล ARC ดีสุดใกล้ design wavelength และไม่คงที่ทุก wavelength หรือมุมรับแสง

**Atmospheric attenuation** มี 3 แบบ: **None** ไม่มีการลดทอนตามบรรยากาศ, **Beer–Lambert** แบบ wavelength เดียวเดิม และ **Spectral Beer–Lambert** ที่ใช้สมการ Kruse–Kim เดียวกันแต่คำนวณทุก wavelength ช่วง 320–2500 nm แล้วเฉลี่ยตามสเปกตรัมอ้างอิงดวงอาทิตย์ โหมด spectral ไม่ใช้ค่าจากช่อง **Attenuation wavelength**

## 3. เพิ่ม obstacle ทึบแสง

1. ที่ **Obstacle shape** เลือก **Opaque box**, **Opaque cylinder** หรือ **Uploaded mesh** การเปลี่ยนชนิดจะกลับไปที่ **Select / pan**
2. หากเลือก mesh ให้เลือกไฟล์ใน **Obstacle mesh (GLB/GLTF)** ก่อน ส่วน box และ cylinder ไม่ต้องอัปโหลดไฟล์
3. คลิก **+ Obstacle** แล้วคลิกตำแหน่งบนแผนที่ สามารถวางหลายจุดและใช้หลายชนิดร่วมกันได้ เลือก **Select / pan** เมื่อต้องการหยุดวาง
4. คลิก marker ของ obstacle บน **Map** หรือ **Results > Site map** เพื่อแก้ชื่อ พิกัด และค่าของวัตถุ สำหรับ box และ cylinder สามารถคลิกพื้นที่ฐานบนแผนที่ได้เช่นกัน รายการด้านข้างแก้ค่าตัวเลขและกด **Remove** เพื่อลบได้
5. ค่าที่ถูกต้องมีผลกับ draft ทันที หากค่าผิดต้องแก้ก่อนปิด editor ตรวจตำแหน่งและค่าทั้งหมด แล้วบันทึก config และรันใหม่

| ชนิด | ค่าที่กำหนด | จุดอ้างอิงและค่าเริ่มต้น |
|---|---|---|
| **Opaque box** | กว้าง ยาว สูง, base height AGL, ground elevation และ yaw | marker อยู่กลางฐาน เริ่มต้น 10 × 10 × 10 เมตร; yaw 0° ให้ด้านยาวชี้เหนือและเพิ่มตามเข็มนาฬิกา |
| **Opaque cylinder** | เส้นผ่านศูนย์กลาง สูง, base height AGL และ ground elevation | marker อยู่กลางฐาน ตั้งตรง เริ่มต้นเส้นผ่านศูนย์กลาง 10 เมตร สูง 10 เมตร; แบบจำลองประมาณวงกลมด้วย 64 ด้าน |
| **Uploaded mesh** | scale, yaw, pitch, roll, base height AGL และ ground elevation | marker วางที่จุด origin ของไฟล์ ไม่จำเป็นต้องอยู่กลางหรือใต้รูปทรง ตรวจ origin ขนาด หน่วย และทิศทางในโปรแกรมสร้างโมเดลก่อน |

ระดับฐานของ box/cylinder เท่ากับ ground elevation บวก base height AGL; สำหรับ mesh คือระดับที่วาง origin แผนที่แสดง footprint สำหรับ box/cylinder แต่แสดงเพียง marker สำหรับ mesh ไม่มี 3D preview ของ mesh ในหน้านี้

GLB/GLTF ต้องเป็นไฟล์ที่รองรับ โดย GLTF ต้องฝัง resource ภายในไฟล์ จำกัดขนาด 50 MiB และหนึ่งล้านสามเหลี่ยม ทุก mesh placement ใน draft ใช้ไฟล์เดียวกัน หากอัปโหลดไฟล์ใหม่ ทุก placement แบบ mesh ใน draft จะเปลี่ยนไปใช้ไฟล์ใหม่ แต่ study ที่ส่งไปก่อนหน้ายังคงอ้างถึง asset เดิม

รูปทรง box และ cylinder สร้างจากโค้ด [obstacles.py](../backend/src/solar_glare/calculation/obstacles.py) ไม่ได้เป็นไฟล์ GLB แยก

## 4. บันทึกและโหลด

- **Save config** ดาวน์โหลด `.sgap` ซึ่งเก็บ settings, PV, receptor, obstacle และไฟล์ mesh ที่อัปโหลดถ้ามี แต่ **ไม่เก็บผลคำนวณ** ต้องดาวน์โหลดผลแยกต่างหาก
- **Load config** รับ `.sgap` หรือ `.zip` ที่เป็น `schemaVersion: 2` และมีข้อมูล PV/receptor ครบเท่านั้น ไม่รองรับการย้ายข้อมูลจาก version 1 หรือเก่ากว่า เมื่อยืนยันแล้ว draft ปัจจุบันจะถูกแทนที่ ผลงานที่กำลังแสดงจะถูกล้าง และเครื่องมือกลับเป็น **Select / pan** ทั้งนี้ไม่ได้ลบ job หรือไฟล์ผลที่ backend เก็บไว้
- **Export GeoJSON** เก็บเฉพาะ features เป็น `[longitude, latitude]` ตามมาตรฐาน GeoJSON พร้อมพารามิเตอร์ PV/receptor/obstacle แบบครบถ้วน ไม่รวม settings ทั้งหมด ไฟล์ mesh, job/results หรือ receptor grid จาก Run contour ส่วน **Import GeoJSON** ตรวจ schema ปัจจุบันและเพิ่ม features เข้า draft เดิมด้วย ID ใหม่; ไม่แทนที่ draft และต้องอัปโหลด shared mesh แยกสำหรับ mesh placement

ก่อนโหลดไฟล์อื่น รีเฟรชหน้า หรือเริ่มรันใหม่ ควรบันทึก config และดาวน์โหลดผลที่ต้องการเก็บ เพราะหน้าเว็บไม่กู้ draft หรือ job ที่เลือกกลับมาอัตโนมัติ และยังไม่มีหน้าค้นหา job เก่า แม้ข้อมูล backend ยังคงอยู่

## 5. รันและตรวจผล

1. ตรวจ study และ obstacle แล้วกด **Run analysis** รอจน job เสร็จ หากไม่สำเร็จให้ตรวจข้อความ error บนหน้าจอ ขณะ job อยู่ในสถานะ queued หรือ running สามารถกด **Cancel analysis** ได้ที่ workspace หรือหัวข้อ Results; การยกเลิกจะลบ partial artifact และ job ที่ completed แล้วยกเลิกไม่ได้
2. ดู **Results > Overview** สำหรับจำนวนเหตุการณ์และ glare minutes ของแต่ละ case/receptor และดูรายละเอียดใน **Events**, **Site map**, **Reflectivity** หรือแท็บอื่นตามต้องการ
3. ดาวน์โหลด **CSV**, **Raw events** และ **Evidence dossier (JSON)** ตามความจำเป็น โดย dossier เป็นข้อมูลประกอบการตรวจสอบ ไม่ใช่ใบรับรอง

ใน **Results > Time patterns** มี heatmap จำนวนเหตุการณ์และ heatmap IEC อีกหนึ่งกราฟ โดยทั้งคู่ใช้วันเป็นแกน X และเวลาในพื้นที่แบบช่วงละ 30 นาทีเป็นแกน Y กราฟ IEC ใช้สีตามระดับสูงสุดที่เกิดจริงในแต่ละช่วง ได้แก่ Exempt, RG1, RG2 และ RG3 พร้อม tooltip แสดงจำนวนของแต่ละระดับ หาก job เก่าไม่มีข้อมูล heatmap IEC ให้รัน analysis ใหม่

หากแก้ draft หลังรันเสร็จ **Results > Site map** จะแสดง features ปัจจุบัน ซึ่งอาจไม่ตรงกับข้อมูลที่ใช้รัน job เดิม ส่วนผลและ dossier ยังอ้างอิง study ที่ส่งไปเดิม ต้องรันใหม่เพื่อวิเคราะห์ตำแหน่งที่แก้แล้ว

แท็บ **Reflectivity** แสดงกราฟ solar-weighted reflectivity เทียบ angle of incidence 0°–89° ของแต่ละ PV พร้อมภาพอธิบาย incident ray, surface normal, reflected ray และ θi/θr โดยค่ามุมวัดจาก normal ไม่ใช่จากพื้นผิว PV รายการ legend ระบุ refractive index ของ glass/coating และ substrate ที่ตั้งไว้ ทั้งนี้ reflectivity คือค่าสัดส่วนแสงสะท้อน ไม่ใช่ refractive index

เลือก PV เพื่อดู:

- แถบสีโปร่งแสงแสดงช่วง incidence ต่ำสุด–สูงสุดที่พบ event จริง
- histogram ราย 1° ใต้กราฟ แยกสี Exempt, RG1, RG2 และ RG3
- จำนวน event และ tooltip ราย bin

ข้อมูลรวมทุก case/receptor ของ PV และนับหลัง dedupe sub-panel ตาม event artifact แล้ว จึงเป็นช่วงที่เกิดใน study นี้ ไม่ใช่ช่วงที่คาดว่าจะเกิด glare ทุกสภาพแวดล้อม และไม่ใช่ผล safety classification

### Run contour: สร้าง receptor grid ชั่วคราว

**Run contour** ใช้ grid แบบสี่เหลี่ยมครอบพื้นที่ footprint รวมของ PV ทั้งหมดโดยเพิ่ม margin รอบนอก ไม่ใช้ receptor ที่ผู้ใช้วางไว้ใน job นี้ ค่าใน **Contour settings** อยู่ใต้ปุ่ม Run contour และแผงนี้ปิดไว้เป็นค่าเริ่มต้น ให้คลิกหัวข้อเพื่อเปิดดูหรือปรับค่า:

- **Contour receptor spacing**: ระยะระหว่าง receptor ค่าเริ่มต้น 200 m
- **Contour margin around PVs**: ระยะขยายรอบ footprint ค่าเริ่มต้น 2,000 m
- **Contour receiver height AGL**: ความสูง receptor ค่าเริ่มต้น 0 m
- **Maximum contour receptors**: จำนวนจุดสูงสุด ค่าเริ่มต้น 2,500
- **Exclude points inside PV footprints**: ตัดจุดที่อยู่ในหรือบน footprint PV

ผล grid ใช้ ground elevation 0 และ aperture 0.01 × 0.01 m ตามค่าเริ่มต้นเดิม ระบบคิด footprint แบบมุมเอียงจริงตาม PV, รวมกรอบทุก PV แล้วสร้าง orthogonal grid หากจำนวนจุดเกิน limit จะไม่สร้าง project/study/job ให้เพิ่ม spacing หรือลด margin

Generated receptors เป็นข้อมูลชั่วคราว: ไม่เพิ่มเข้า draft, ไม่แก้ manual receptors และไม่ถูกบันทึกใน `.sgap` หรือ GeoJSON อย่างไรก็ตาม configuration ที่ส่งเข้า backend สำหรับ job นี้จะมี receptor ทั้ง grid และ evidence dossier จะเก็บข้อมูลชุดดังกล่าว

แท็บ **Results > Contour map** จะแสดง:

- พื้นที่สี่เหลี่ยมของแต่ละ receptor แบบสีโปร่งใสสำหรับ Exempt, RG1, RG2 และ RG3
- เส้นแบ่งเขตชั้น RG1/RG2/RG3 ระหว่าง receptor ที่อยู่ติดกัน
- PV location, obstacle และ marker receptor ที่มี tooltip แสดง risk
- ตัวกรอง case; หากเลือก All cases ระบบใช้ risk สูงสุดของ receptor จากทุก case/PV

เส้นเหล่านี้แบ่งค่าตาม grid แบบ categorical เท่านั้น ยังไม่มี interpolation ระหว่างจุด ไม่ใช้ DEM/terrain และไม่ใช่เส้นเขต exposure ที่ตรวจรับหรือผล safety classification

หากต้องการ contour study ให้ตรวจจำนวนจุดก่อนกดรัน, ตรวจพิกัดและ footprint PV ให้ถูกต้อง แล้วรีเฟรช/Load config หลังดาวน์โหลดผลเท่านั้น เพราะ grid ที่แสดงชั่วคราวจะถูกล้าง แต่ backend record และผลดาวน์โหลดยังคงอยู่

## 6. ทดลองเปรียบเทียบก่อนและหลังเพิ่ม obstacle

1. บันทึก config ที่ยังไม่มี obstacle แล้วรันและดาวน์โหลดผล จด glare minutes หรือจำนวน events ของ case/receptor ที่ต้องการเปรียบเทียบ
2. หากผลเดิมไม่มี glare ให้เลือกสถานการณ์และช่วงเวลาที่เกิด glare ก่อน มิฉะนั้นการไม่เห็นผลต่างไม่ช่วยยืนยันการบัง ตัวอย่างที่ดาวน์โหลดไม่ได้รับประกันว่าจะเกิด glare หลังเปลี่ยนค่าหรือเลือกช่วงเวลาสั้น
3. คงค่า PV, receptor, site, เวลา และบรรยากาศเดิม เพิ่ม obstacle ในตำแหน่งและระดับที่อาจตัดแนวจากดวงอาทิตย์ถึงแผง หรือจากแผงถึง receptor แล้วบันทึก config ใหม่เป็นอีกชื่อเพื่อเก็บไฟล์เดิม
4. รันอีกครั้งและเปรียบเทียบ case/receptor และช่วงเวลาเดียวกัน การบังอาจลด events ที่ตรวจพบ แต่การวาง obstacle ไม่ได้รับประกันว่าผลจะเปลี่ยน
5. หากผลไม่ต่าง ให้ตรวจชนิด ขนาด พิกัด ระดับพื้น ความสูง และทิศทาง mesh รวมถึงแนวรังสีและช่วงเวลา footprint บนแผนที่เพียงอย่างเดียวไม่ได้ยืนยันว่าตัดแนวรังสี

การบังในโปรแกรมเป็นแบบทึบ 100% สำหรับ sample ray ที่ตัดผิววัตถุ ไม่ได้จำลองความโปร่งใส การบังบางส่วน ภูมิประเทศ หรือพื้นที่ทั้งหมดของ receptor การเปรียบเทียบนี้จึงเป็นเพียงการตรวจ workflow ไม่ใช่การพิสูจน์ความแม่นยำหรือความปลอดภัย
