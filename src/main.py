import sys, os, json, csv, math
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap, QImage, QColor
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QPushButton,QFileDialog,
 QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,QSpinBox,QSlider,QComboBox,QCheckBox,
 QMessageBox,QListWidget,QListWidgetItem,QColorDialog,QProgressBar,QLineEdit,QDoubleSpinBox)

APP="PaintCraft Studio PRO 2"
CONFIG=Path.home()/".paintcraft_studio_pro2.json"

def load_settings():
    try: return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception: return {"line_color":"#202020","detail":"High","scale":1}

def save_settings(s):
    try: CONFIG.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
    except Exception: pass

def rgbhex(rgb): return '#%02X%02X%02X'%tuple(map(int,rgb))
def hexrgb(s): return tuple(QColor(s).getRgb()[:3])

def palette_kmeans(rgb,n):
    # downsample for palette calculation, then classify full image
    h,w=rgb.shape[:2]
    sample=cv2.resize(rgb,(min(w,700),min(h,700)),interpolation=cv2.INTER_AREA)
    data=sample.reshape(-1,3).astype(np.float32)
    criteria=(cv2.TERM_CRITERIA_EPS+cv2.TERM_CRITERIA_MAX_ITER,40,0.5)
    _,_,centers=cv2.kmeans(data,n,None,criteria,3,cv2.KMEANS_PP_CENTERS)
    centers=np.clip(centers,0,255).astype(np.uint8)
    flat=rgb.reshape(-1,3).astype(np.int16)
    out=np.empty((len(flat),),np.uint8)
    # batch nearest center to avoid huge temporary array
    for st in range(0,len(flat),250000):
        x=flat[st:st+250000]
        dist=((x[:,None,:]-centers[None,:,:])**2).sum(axis=2)
        out[st:st+len(x)]=dist.argmin(axis=1)
    return centers,out.reshape(h,w)

def create_regions(rgb,palette,ids,detail,min_area,line_hex):
    h,w=ids.shape
    labels=ids.copy()
    # Smooth boundaries; simplification setting removes tiny regions more aggressively
    k=3 if detail=="High" else 5
    labels=cv2.medianBlur(labels.astype(np.uint8),k)
    threshold=min_area if detail=="High" else min_area*2
    for ci in range(len(palette)):
        mask=(labels==ci).astype(np.uint8)
        count,cc,stats,_=cv2.connectedComponentsWithStats(mask,8)
        for j in range(1,count):
            area=stats[j,cv2.CC_STAT_AREA]
            if area<threshold:
                comp=(cc==j).astype(np.uint8)
                dil=cv2.dilate(comp,np.ones((3,3),np.uint8),iterations=2)
                vals=labels[dil>0]
                vals=vals[vals!=ci]
                if vals.size: labels[cc==j]=np.bincount(vals,minlength=len(palette)).argmax()
    # Recalculate palette colors as user-editable palette remains fixed
    colored=palette[labels]
    edge=np.zeros((h,w),np.uint8)
    edge[:,1:]|=(labels[:,1:]!=labels[:,:-1]).astype(np.uint8)*255
    edge[1:,:]|=(labels[1:,:]!=labels[:-1,:]).astype(np.uint8)*255
    edge=cv2.dilate(edge,np.ones((2,2),np.uint8),iterations=1)
    line=hexrgb(line_hex)
    outline=np.full((h,w,3),255,np.uint8)
    outline[edge>0]=line
    # Label at component centroid, only if component large enough
    im=Image.fromarray(outline); draw=ImageDraw.Draw(im)
    try: font=ImageFont.truetype("arial.ttf",max(9,min(w,h)//95))
    except: font=ImageFont.load_default()
    for ci in range(len(palette)):
        count,cc,stats,cent=cv2.connectedComponentsWithStats((labels==ci).astype(np.uint8),8)
        comps=sorted(((stats[j,cv2.CC_STAT_AREA],j) for j in range(1,count)),reverse=True)
        for area,j in comps:
            if area<max(threshold,(w*h)//4500): continue
            x,y=cent[j]; draw.text((int(x),int(y)),str(ci+1),fill=line,font=font,anchor="mm")
    areas=np.bincount(labels.ravel(),minlength=len(palette))
    return np.array(im),colored,labels,areas

def make_legend(palette,areas):
    W=520; row=38; margin=20
    im=Image.new("RGB",(W,margin*2+len(palette)*row),"white"); d=ImageDraw.Draw(im)
    try: f=ImageFont.truetype("arial.ttf",18)
    except: f=ImageFont.load_default()
    total=max(1,int(areas.sum()))
    for i,c in enumerate(palette):
        y=margin+i*row; col=tuple(map(int,c))
        d.rectangle((margin,y,margin+30,y+25),fill=col,outline="black")
        d.text((margin+45,y+2),f"{i+1:02d}  {rgbhex(c)}  {areas[i]/total*100:.1f}%",fill="black",font=f)
    return im

def upscale_pixel(img,scale):
    if scale<=1:return img
    return cv2.resize(img,(img.shape[1]*scale,img.shape[0]*scale),interpolation=cv2.INTER_NEAREST)

def tile_image(img,rows,cols,outdir):
    outdir=Path(outdir)/"tiled"; outdir.mkdir(parents=True,exist_ok=True)
    h,w=img.shape[:2]; tw=math.ceil(w/cols); th=math.ceil(h/rows)
    canvas=np.full((th*rows,tw*cols,3),255,np.uint8); canvas[:h,:w]=img
    for r in range(rows):
        for c in range(cols):
            tile=canvas[r*th:(r+1)*th,c*tw:(c+1)*tw]
            letter=chr(ord('A')+r) if r<26 else f"R{r+1}"
            Image.fromarray(tile).save(outdir/f"{letter}-{c+1}.png")

class Worker(QThread):
    done=Signal(object); error=Signal(str)
    def __init__(self,rgb,n,detail,area,line,palette_override=None):
        super().__init__(); self.rgb=rgb.copy(); self.n=n; self.detail=detail; self.area=area; self.line=line; self.override=palette_override
    def run(self):
        try:
            if self.override is None: palette,ids=palette_kmeans(self.rgb,self.n)
            else:
                palette=np.array(self.override,np.uint8); flat=self.rgb.reshape(-1,3).astype(np.int16); ids=np.empty(len(flat),np.uint8)
                for st in range(0,len(flat),250000):
                    x=flat[st:st+250000]; ids[st:st+len(x)]=(((x[:,None,:]-palette[None,:,:])**2).sum(2)).argmin(1)
                ids=ids.reshape(self.rgb.shape[:2])
            result=create_regions(self.rgb,palette,ids,self.detail,self.area,self.line)
            self.done.emit((palette,*result))
        except Exception as e:self.error.emit(str(e))

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle(APP); self.resize(1450,900)
        self.settings=load_settings(); self.source=None; self.palette=None; self.outline=None; self.color=None; self.labels=None; self.areas=None; self.worker=None
        root=QWidget(); self.setCentralWidget(root); lay=QHBoxLayout(root)
        panel=QGroupBox("Создание схемы"); panel.setMinimumWidth(330); f=QFormLayout(panel)
        self.colors=QSpinBox(); self.colors.setRange(3,64); self.colors.setValue(20)
        self.detail=QComboBox(); self.detail.addItems(["High","Simplified"]); self.detail.setCurrentText(self.settings.get("detail","High"))
        self.scale=QComboBox(); self.scale.addItems(["1x","2x","3x","4x","6x","8x","9x","12x"]); self.scale.setCurrentText(f"{self.settings.get('scale',1)}x")
        self.min_area=QSpinBox(); self.min_area.setRange(5,10000); self.min_area.setValue(100)
        self.load=QPushButton("1. Загрузить изображение"); self.generate=QPushButton("2. Создать раскраску")
        self.generate.setEnabled(False); self.save=QPushButton("Экспорт всех результатов"); self.save.setEnabled(False)
        self.line=QPushButton("Цвет контуров и номеров"); self.line_hex=self.settings.get("line_color","#202020")
        self.palette_list=QListWidget(); self.palette_list.setMaximumHeight(210)
        self.edit_color=QPushButton("Изменить цвет выбранного номера")
        self.manual=QPushButton("Применить палитру и пересоздать")
        self.status=QLabel("Загрузите изображение."); self.status.setWordWrap(True)
        self.progress=QProgressBar(); self.progress.setRange(0,0); self.progress.hide()
        f.addRow("Цветов:",self.colors); f.addRow("Детализация:",self.detail); f.addRow("Масштаб пиксельной схемы:",self.scale); f.addRow("Минимальный размер области:",self.min_area)
        f.addRow(self.load); f.addRow(self.generate); f.addRow(self.line); f.addRow("Палитра (двойной клик тоже редактирует):",self.palette_list); f.addRow(self.edit_color); f.addRow(self.manual); f.addRow(self.save); f.addRow(self.progress); f.addRow(self.status)
        self.preview=QLabel("Предпросмотр"); self.preview.setAlignment(Qt.AlignCenter); self.preview.setMinimumSize(700,600); self.preview.setStyleSheet("background:#252525;color:#ddd")
        self.view=QComboBox(); self.view.addItems(["Схема с номерами","Цветное изображение"]); self.view.currentIndexChanged.connect(self.show_result)
        right=QVBoxLayout(); right.addWidget(self.view); right.addWidget(self.preview,1)
        lay.addWidget(panel); lay.addLayout(right,1)
        self.load.clicked.connect(self.load_image); self.generate.clicked.connect(self.start); self.line.clicked.connect(self.choose_line); self.edit_color.clicked.connect(self.edit_palette); self.manual.clicked.connect(self.start_manual); self.save.clicked.connect(self.export_all); self.palette_list.itemDoubleClicked.connect(lambda _:self.edit_palette())
    def load_image(self):
        path,_=QFileDialog.getOpenFileName(self,"Фото","","Images (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:return
        try:
            im=Image.open(path).convert("RGB"); im.thumbnail((2200,2200),Image.Resampling.LANCZOS); self.source=np.array(im)
            self.preview_array(self.source); self.generate.setEnabled(True); self.status.setText(f"Загружено: {im.width}×{im.height}")
        except Exception as e: QMessageBox.critical(self,"Ошибка",str(e))
    def choose_line(self):
        c=QColorDialog.getColor(QColor(self.line_hex),self)
        if c.isValid(): self.line_hex=c.name(); self.settings["line_color"]=self.line_hex; save_settings(self.settings)
    def start(self): self.run_worker(None)
    def start_manual(self):
        if self.palette is not None:self.run_worker(self.palette.tolist())
    def run_worker(self,override):
        if self.source is None:return
        if self.worker and self.worker.isRunning():return
        self.generate.setEnabled(False); self.save.setEnabled(False); self.progress.show(); self.status.setText("Создание схемы в фоновом режиме…")
        self.worker=Worker(self.source,self.colors.value(),self.detail.currentText(),self.min_area.value(),self.line_hex,override)
        self.worker.done.connect(self.completed); self.worker.error.connect(self.failed); self.worker.finished.connect(self.finished); self.worker.start()
    def finished(self): self.progress.hide(); self.generate.setEnabled(self.source is not None)
    def completed(self,result):
        self.palette,self.outline,self.color,self.labels,self.areas=result; self.save.setEnabled(True); self.palette_list.clear()
        for i,c in enumerate(self.palette): self.palette_list.addItem(QListWidgetItem(f"{i+1:02d}  {rgbhex(c)}"))
        self.show_result(); self.status.setText(f"Готово: {len(self.palette)} цветов, {self.outline.shape[1]}×{self.outline.shape[0]} px")
    def failed(self,msg): self.status.setText("Ошибка генерации"); QMessageBox.critical(self,"Ошибка",msg)
    def edit_palette(self):
        row=self.palette_list.currentRow()
        if row<0 or self.palette is None:return
        c=QColorDialog.getColor(QColor(rgbhex(self.palette[row])),self)
        if c.isValid():
            self.palette[row]=np.array(c.getRgb()[:3],np.uint8); self.palette_list.item(row).setText(f"{row+1:02d}  {rgbhex(self.palette[row])}")
    def show_result(self):
        if self.outline is None:return
        arr=self.color if self.view.currentIndex()==1 else self.outline
        self.preview_array(arr)
    def preview_array(self,arr):
        im=Image.fromarray(arr); im.thumbnail((1100,850)); raw=im.tobytes(); q=QImage(raw,im.width,im.height,im.width*3,QImage.Format_RGB888).copy(); self.preview.setPixmap(QPixmap.fromImage(q))
    def export_all(self):
        if self.outline is None:return
        folder=QFileDialog.getExistingDirectory(self,"Папка экспорта")
        if not folder:return
        try:
            scale=int(self.scale.currentText().replace("x","")); outline=upscale_pixel(self.outline,scale); color=upscale_pixel(self.color,scale)
            Image.fromarray(outline).save(Path(folder)/"Раскраска_по_номерам.png")
            Image.fromarray(color).save(Path(folder)/"Готовая_раскраска.png")
            make_legend(self.palette,self.areas).save(Path(folder)/"Легенда.png")
            Image.fromarray(outline).save(Path(folder)/"Раскраска_по_номерам.pdf","PDF",resolution=300)
            with open(Path(folder)/"Палитра.csv","w",newline="",encoding="utf-8-sig") as f:
                wr=csv.writer(f,delimiter=";"); wr.writerow(["Номер","HEX","R","G","B","Площадь px","Доля %"]); total=max(1,int(self.areas.sum()))
                for i,c in enumerate(self.palette):
                    r,g,b=map(int,c); wr.writerow([i+1,rgbhex(c),r,g,b,int(self.areas[i]),round(int(self.areas[i])/total*100,2)])
            rows,ok=QSpinBox(),None
            rows.setRange(1,30); rows.setValue(2)
            cols=QSpinBox(); cols.setRange(1,30); cols.setValue(2)
            from PySide6.QtWidgets import QDialog,QDialogButtonBox,QVBoxLayout,QLabel
            dlg=QDialog(self); dlg.setWindowTitle("Нарезка схемы на листы"); v=QVBoxLayout(dlg); v.addWidget(QLabel("Число строк и столбцов фрагментов"))
            v.addWidget(rows); v.addWidget(cols); bb=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel); v.addWidget(bb); bb.accepted.connect(dlg.accept); bb.rejected.connect(dlg.reject)
            if dlg.exec(): tile_image(outline,rows.value(),cols.value(),folder)
            self.status.setText("Экспорт завершён: PNG, PDF, легенда, CSV и при выборе — фрагменты.")
        except Exception as e: QMessageBox.critical(self,"Ошибка экспорта",str(e))

if __name__=="__main__":
    app=QApplication(sys.argv); win=MainWindow(); win.show(); sys.exit(app.exec())
