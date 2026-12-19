# rev 1.1
"""
colorbench/qt/card_page.py

The Color Card (Qt migration step 4p). Reached from a color, never from the sidebar. A color with no recipe has
no card. A photo-only card (Inspect, or a physical mix) shows the measured color. An ordinary mix card shows the
Predicted color, the photo-measured color, and the one decision to make: Keep the prediction, or Replace it with
a photo (choose a photo, position a square on it, the square's average becomes the measured color). Save this
card records the decision. Export PDF writes a new revision only when something changed; Force reprint always
writes one.
"""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from colorbench.core import cards, database, images
from colorbench.qt.batch_dialog import BatchDialog
from colorbench.qt.mixer_page import set_swatch, swatch

PHOTO_FILTER = "Photos (*.jpg *.jpeg *.png *.webp *.tif *.tiff)"
SWATCH = 150
MIN_SQUARE_PX = 30            # smallest crop square, in pixels on screen
HANDLE = 14
TIER_COLORS = {"good": "#43a967", "fair": "#c9962b", "rough": "#c85850"}


def pil_to_pixmap(img):
    img = img.convert("RGB")
    qimage = QImage(img.tobytes("raw", "RGB"), img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimage.copy())


class CropView(QWidget):
    """A photo with a square on it. The square moves when dragged and grows from its bottom-right handle; its
    position is kept in the photo's own pixels, so what is drawn and what is cropped always agree."""

    def __init__(self, image, natural, parent=None):
        super().__init__(parent)
        self.pixmap = pil_to_pixmap(image)
        self.nat_w, self.nat_h = natural
        self.setMinimumSize(420, 300)
        side = min(self.nat_w, self.nat_h) * 0.45
        self.sq = [(self.nat_w - side) / 2, (self.nat_h - side) / 2, side]       # x, y, size, in photo pixels
        self._drag = None

    # ----- geometry --------------------------------------------------------------------------------------------
    def scale(self):
        return min(self.width() / self.nat_w, self.height() / self.nat_h)

    def origin(self):
        s = self.scale()
        return QPointF((self.width() - self.nat_w * s) / 2, (self.height() - self.nat_h * s) / 2)

    def square_rect(self):
        s, o = self.scale(), self.origin()
        x, y, size = self.sq
        return QRectF(o.x() + x * s, o.y() + y * s, size * s, size * s)

    def handle_rect(self):
        r = self.square_rect()
        return QRectF(r.right() - HANDLE, r.bottom() - HANDLE, HANDLE, HANDLE)

    def crop(self):
        """(x, y, size) in the photo's own pixels, as whole numbers."""
        x, y, size = self.sq
        return round(x), round(y), round(size)

    # ----- dragging (also used directly by tests) ----------------------------------------------------------------
    def press(self, pos):
        pos = QPointF(pos)
        if self.handle_rect().contains(pos):
            self._drag = ("resize", pos, list(self.sq))
        elif self.square_rect().contains(pos):
            self._drag = ("move", pos, list(self.sq))
        else:
            self._drag = None
        return self._drag is not None

    def drag(self, pos):
        if self._drag is None:
            return
        mode, start, orig = self._drag
        s = self.scale()
        dx, dy = (QPointF(pos).x() - start.x()) / s, (QPointF(pos).y() - start.y()) / s
        x, y, size = orig
        if mode == "move":
            self.sq = [max(0, min(x + dx, self.nat_w - size)), max(0, min(y + dy, self.nat_h - size)), size]
        else:
            new = max(MIN_SQUARE_PX / s, min(size + (dx + dy) / 2, min(self.nat_w, self.nat_h)))
            new = min(new, self.nat_w - x, self.nat_h - y)
            self.sq = [x, y, new]
        self.update()

    def release(self):
        self._drag = None

    def mousePressEvent(self, event):
        self.press(event.position())

    def mouseMoveEvent(self, event):
        self.drag(event.position())

    def mouseReleaseEvent(self, event):
        self.release()

    # ----- painting --------------------------------------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(40, 40, 40))
        s, o = self.scale(), self.origin()
        target = QRectF(o.x(), o.y(), self.nat_w * s, self.nat_h * s)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
        r = self.square_rect()
        shade = QColor(0, 0, 0, 110)
        for part in (QRectF(target.left(), target.top(), target.width(), r.top() - target.top()),
                     QRectF(target.left(), r.bottom(), target.width(), target.bottom() - r.bottom()),
                     QRectF(target.left(), r.top(), r.left() - target.left(), r.height()),
                     QRectF(r.right(), r.top(), target.right() - r.right(), r.height())):
            p.fillRect(part, shade)
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.drawRect(r)
        p.fillRect(self.handle_rect(), QColor(255, 255, 255))


class CropDialog(QDialog):
    """Choose where on the photo to measure. `crop` is (x, y, size) in the photo's pixels after OK."""

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Position the crop square")
        self.path = path
        self.crop = None
        layout = QVBoxLayout(self)
        self.name_label = QLabel(Path(path).name)
        layout.addWidget(self.name_label)
        self.error = QLabel("")
        self.error.setWordWrap(True)
        self.view = None
        self.ok_button = QPushButton("Use this crop")
        self.cancel_button = QPushButton("Cancel")
        try:
            image, natural = cards.preview_image(path)
        except images.IMAGE_ERRORS as exc:
            self.error.setText(f"Could not read that photo -- {exc}")
            self.ok_button.setEnabled(False)
        else:
            self.view = CropView(image, natural)
            layout.addWidget(self.view, 1)
            hint = QLabel("Drag the square to move it; drag its bottom-right corner to resize it.")
            layout.addWidget(hint)
        layout.addWidget(self.error)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.cancel_button); row.addWidget(self.ok_button)
        layout.addLayout(row)
        self.ok_button.clicked.connect(self.accept_crop)
        self.cancel_button.clicked.connect(self.reject)
        self.resize(720, 560)

    def accept_crop(self):
        x, y, size = self.view.crop()
        if size <= 0:
            self.error.setText("Something about the crop square is off -- close this and try again.")
            return
        self.crop = (x, y, size)
        self.accept()


class CardPage(QWidget):
    def __init__(self, context):
        super().__init__()
        self.context = context
        self.number = None
        self.return_to = None
        self.card = None
        self.pending = None               # None (untouched), "keep", or {"file", "crop", "hex", "pixmap"}
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 8)
        title = QLabel("Card")
        f = title.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 6); title.setFont(f)
        outer.addWidget(title)
        outer.addWidget(self.scroll, 1)
        self.body = None
        self.export_message = QLabel("")

    # ----- paths --------------------------------------------------------------------------------------------------
    def photos_dir(self):
        return Path(self.context.db_path).parent / "photos"

    def cards_dir(self):
        return Path(self.context.db_path).parent / "cards"

    # ----- navigation ---------------------------------------------------------------------------------------------
    def show_color(self, number):
        self.number = number
        self.return_to = None
        self.load()

    def receive(self, return_to=None):
        self.return_to = return_to

    def refresh(self):
        if self.number is not None:
            self.load()

    def load(self):
        self.pending = None
        with database.connection(self.context.db_path) as conn:
            self.card = cards.get_card(conn, self.number)
        self._build()

    def exit(self):
        if self.context.navigator:
            self.context.navigator("palette" if self.return_to == "palette" else "library")

    # ----- building ------------------------------------------------------------------------------------------------
    def _build(self):
        body = QWidget()
        self.layout_ = QVBoxLayout(body)
        self.layout_.setContentsMargins(0, 0, 8, 0)
        self.scroll.setWidget(body)
        self.body = body
        self.title_label = self.meta_label = None
        self.msgbox = self.save_message = self.save_button = None
        self.keep_button = self.replace_button = None
        self.export_button = self.force_button = self.open_button = None
        self.exit_button = None
        self.hex_label = self.note_label = self.source_label = None
        self.photo_label = self.placeholder = self.measured_swatch = None
        self.measured_info = None
        self.match_label = None
        self.ingredient_rows = []
        self.batch_button = None
        card = self.card
        if card is None:
            self.layout_.addWidget(QLabel("Color not found."))
            self.layout_.addStretch(1)
            return
        color, recipe, variant = card["color"], card["recipe"], card["variant"]
        if variant == "none":
            self.notice = QLabel(f"Color #{color['number']} — {color['name']} — has no recipe, so it has no card. "
                                 "Only a color made in the mixer, or a New Color entry with its physical mix "
                                 "recorded, gets one.")
            self.notice.setWordWrap(True)
            self.layout_.addWidget(self.notice)
            self.exit_button = QPushButton("Exit")
            self.exit_button.clicked.connect(self.exit)
            self.layout_.addWidget(self.exit_button, 0, Qt.AlignmentFlag.AlignLeft)
            self.layout_.addStretch(1)
            return
        self.title_label = QLabel(color["name"])
        f = self.title_label.font(); f.setBold(True); f.setPointSizeF(f.pointSizeF() + 8); self.title_label.setFont(f)
        self.meta_label = QLabel(f"Card #{color['number']} — created {recipe['created_at']}")
        self.layout_.addWidget(self.title_label)
        self.layout_.addWidget(self.meta_label)
        if variant == "physical_mix":
            self._build_physical_mix(color, recipe)
        elif variant == "photo_only":
            self._build_photo_only(color, recipe)
        else:
            self._build_mix(color, recipe)
        self.layout_.addWidget(self._ingredients(card))
        self.layout_.addWidget(self._export_row())
        self.layout_.addStretch(1)

    def _block(self, caption):
        label = QLabel(caption.upper())
        label.setEnabled(False)
        self.layout_.addWidget(label)

    def _color_row(self, picture, hex_text, notes):
        row = QHBoxLayout()
        row.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        info = QVBoxLayout()
        self.hex_label = QLabel(hex_text)
        hf = self.hex_label.font(); hf.setBold(True); hf.setPointSizeF(hf.pointSizeF() + 4); self.hex_label.setFont(hf)
        info.addWidget(self.hex_label)
        notes_labels = []
        for text in notes:
            n = QLabel(text); n.setWordWrap(True)
            info.addWidget(n)
            notes_labels.append(n)
        info.addStretch(1)
        row.addLayout(info, 1)
        wrap = QWidget(); wrap.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        self.layout_.addWidget(wrap)
        return notes_labels

    def _picture(self, filename):
        """A framed picture of a stored crop (None when the file is missing)."""
        path = self.photos_dir() / filename if filename else None
        if not path or not path.exists():
            return None
        pix = QPixmap(str(path))
        if pix.isNull():
            return None
        label = QLabel()
        label.setPixmap(pix.scaled(SWATCH, SWATCH, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation))
        label.setFrameShape(QFrame.Shape.Box)
        return label

    def _placeholder(self, text):
        label = QLabel(text)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setFrameShape(QFrame.Shape.Box)
        label.setFixedSize(SWATCH, SWATCH)
        label.setEnabled(False)
        return label

    def _build_physical_mix(self, color, recipe):
        has_photo = bool(recipe["photo_filename"])
        self._block("Measured" + (" — with reference photo" if has_photo else ""))
        hex_value = recipe["measured_hex"] or color["hex_value"]
        box = swatch(SWATCH)
        set_swatch(box, hex_value)
        self.measured_swatch = box
        via = "via photo" if has_photo else "via colorimeter"
        when = f" on {recipe['verified_at']}" if recipe["verified_at"] else ""
        self._color_row(box, hex_value, [f"Measured {via}{when} -- this is the color chosen when this sample was "
                                         "measured, whatever the recipe below achieves."])
        picture = self._picture(self.card["photo_crop_filename"])
        if picture is not None:
            self._block("Reference photo")
            self.photo_label = picture
            self.layout_.addWidget(picture, 0, Qt.AlignmentFlag.AlignLeft)
        self._exit_row()
        self._match(recipe, with_target=False)

    def _build_photo_only(self, color, recipe):
        self._block("Measured by photo")
        picture = self._picture(self.card["photo_crop_filename"])
        self.photo_label = picture
        self.placeholder = None if picture is not None else self._placeholder("no photo on file")
        when = f" on {recipe['verified_at']}" if recipe["verified_at"] else ""
        notes = [f"Catalogued from a photograph{when} -- this is always the color's official value, whatever the "
                 "recipe below achieves."]
        if recipe["original_photo_filename"]:
            notes.append(f"Source: {recipe['original_photo_filename']}")
        self._color_row(picture or self.placeholder, color["hex_value"], notes)
        self._exit_row()
        self._match(recipe, with_target=False)

    def _build_mix(self, color, recipe):
        self._block("Predicted")
        box = swatch(SWATCH)
        set_swatch(box, color["hex_value"])
        self.predicted_swatch = box
        self._color_row(box, color["hex_value"],
                        ["Computed by mixbox from the recipe. Never changes, whatever you decide below."])
        self._match(recipe, with_target=True)
        self._block("Measured, from photo")
        self.photo_slot = QWidget()
        self.photo_slot_layout = QHBoxLayout(self.photo_slot)
        self.photo_slot_layout.setContentsMargins(0, 0, 0, 0)
        self.measured_info_box = QVBoxLayout()
        self.measured_hex = QLabel("—")
        hf = self.measured_hex.font(); hf.setBold(True); hf.setPointSizeF(hf.pointSizeF() + 4); self.measured_hex.setFont(hf)
        self.measured_note = QLabel("—"); self.measured_note.setWordWrap(True)
        self.measured_source = QLabel(""); self.measured_source.setWordWrap(True)
        for w in (self.measured_hex, self.measured_note, self.measured_source):
            self.measured_info_box.addWidget(w)
        self.measured_info_box.addStretch(1)
        self.picture_holder = QVBoxLayout()
        self.photo_slot_layout.addLayout(self.picture_holder)
        self.photo_slot_layout.addLayout(self.measured_info_box, 1)
        self.layout_.addWidget(self.photo_slot)
        self._show_stored_photo()

        row = QHBoxLayout()
        self.keep_button = QPushButton("Keep")
        self.replace_button = QPushButton("Replace")
        row.addWidget(self.keep_button); row.addWidget(self.replace_button); row.addStretch(1)
        self.layout_.addLayout(row)
        state = recipe["verification_state"]
        self.msgbox = QLabel("Kept" if state == "keep" else "Replaced" if state == "replace" else "")
        self.layout_.addWidget(self.msgbox)
        self.save_button = QPushButton("Save this card")
        self.save_message = QLabel("")
        self.save_message.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.save_button)
        self.exit_button = QPushButton("Exit")
        row.addWidget(self.exit_button); row.addStretch(1)
        self.layout_.addLayout(row)
        self.layout_.addWidget(self.save_message)
        self.keep_button.clicked.connect(self.keep)
        self.replace_button.clicked.connect(self.replace)
        self.save_button.clicked.connect(self.save)
        self.exit_button.clicked.connect(self.exit)

    def _exit_row(self):
        row = QHBoxLayout()
        self.exit_button = QPushButton("Exit")
        self.exit_button.clicked.connect(self.exit)
        row.addWidget(self.exit_button); row.addStretch(1)
        self.layout_.addLayout(row)

    def _match(self, recipe, with_target):
        tier = self.card["match_tier"]
        if not tier:
            return
        text = f"{tier['label']} — achieves {recipe['achieved_hex']}"
        if with_target and recipe["target_hex"]:
            text += f" against target {recipe['target_hex']}"
        text += f", ΔE {recipe['delta_e']}"
        self.match_label = QLabel(text)
        self.match_label.setProperty("tier", tier["cls"])
        self.match_label.setStyleSheet(f"color: {TIER_COLORS[tier['cls']]}; font-weight: bold;")
        self.match_label.setWordWrap(True)
        self.layout_.addWidget(self.match_label)

    def _ingredients(self, card):
        box = QFrame()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 8, 0, 0)
        head = QLabel("Ingredients")
        hf = head.font(); hf.setBold(True); head.setFont(hf)
        col.addWidget(head)
        self.ingredient_rows = []
        if not card["ingredients"]:
            col.addWidget(QLabel("No recipe — Accept was used without a Suggest result."))
        for ing in card["ingredients"]:
            row = QHBoxLayout()
            sw = swatch(18)
            set_swatch(sw, ing["hex"])
            brand = f" ({ing['brand']})" if ing.get("brand") else ""
            label = QLabel(f"#{ing['number']} {ing['name']}{brand} — {ing['percentage']}%")
            row.addWidget(sw); row.addWidget(label, 1)
            col.addLayout(row)
            self.ingredient_rows.append(label)
        if any(i["percentage"] > 0 for i in card["ingredients"]):
            self.batch_button = QPushButton("Prepare batch")
            self.batch_button.clicked.connect(lambda: self._run_dialog(BatchDialog(card["ingredients"], self)))
            col.addWidget(self.batch_button, 0, Qt.AlignmentFlag.AlignLeft)
        return box

    def _export_row(self):
        box = QFrame()
        col = QVBoxLayout(box)
        col.setContentsMargins(0, 8, 0, 0)
        state = self.card["state"]
        text = (f"Current revision: {state['revision']} — exported {state['exported_at']} — file: {state['filename']}"
                if state else "Not yet exported.")
        self.revision_label = QLabel(text)
        self.revision_label.setWordWrap(True)
        col.addWidget(self.revision_label)
        row = QHBoxLayout()
        self.export_button = QPushButton("Export PDF")
        self.force_button = QPushButton("Force reprint")
        self.open_button = QPushButton("Open PDF")
        self.open_button.setEnabled(bool(state) and (self.cards_dir() / state["filename"]).exists())
        for b in (self.export_button, self.force_button, self.open_button):
            row.addWidget(b)
        row.addStretch(1)
        col.addLayout(row)
        self.export_message = QLabel("")
        self.export_message.setWordWrap(True)
        col.addWidget(self.export_message)
        self.export_button.clicked.connect(lambda: self.export(False))
        self.force_button.clicked.connect(lambda: self.export(True))
        self.open_button.clicked.connect(self.open_pdf)
        return box

    # ----- the measured block of a mix card -----------------------------------------------------------------------
    def _set_picture(self, widget):
        while self.picture_holder.count():
            item = self.picture_holder.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.picture_holder.addWidget(widget, 0, Qt.AlignmentFlag.AlignTop)
        self.current_picture = widget

    def _show_stored_photo(self):
        recipe = self.card["recipe"]
        picture = self._picture(self.card["photo_crop_filename"])
        if picture is not None:
            self._set_picture(picture)
            self.measured_hex.setText(recipe["measured_hex"] or "—")
            self.measured_note.setText(f"verified {recipe['verified_at']}")
            self.measured_source.setText(f"Source: {recipe['original_photo_filename']}"
                                         if recipe["original_photo_filename"] else "")
            for w in (self.measured_hex, self.measured_note):
                w.show()
            self.measured_source.setVisible(bool(recipe["original_photo_filename"]))
        else:
            self._set_picture(self._placeholder("no photo yet"))
            for w in (self.measured_hex, self.measured_note, self.measured_source):
                w.hide()

    def _show_pending_replace(self):
        p = self.pending
        label = QLabel()
        label.setPixmap(p["pixmap"].scaled(SWATCH, SWATCH, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))
        label.setFrameShape(QFrame.Shape.Box)
        self._set_picture(label)
        self.measured_hex.setText(p["hex"]); self.measured_hex.show()
        self.measured_note.setText("not yet saved"); self.measured_note.show()
        self.measured_source.setText(f"Source: {Path(p['file']).name}"); self.measured_source.show()

    # ----- decisions -------------------------------------------------------------------------------------------------
    def keep(self):
        self.pending = "keep"
        self.msgbox.setText("Kept")
        self._show_stored_photo()

    def replace(self):
        path = self._choose_photo()
        if not path:
            return
        dialog = CropDialog(path, self)
        if not self._run_dialog(dialog) or dialog.crop is None:
            return
        x, y, size = dialog.crop
        try:
            region, hex_value = cards.crop_region(path, x, y, size)
        except (ValueError, *images.IMAGE_ERRORS) as exc:
            self.save_message.setText(f"Could not read that crop -- {exc}")
            return
        self.pending = {"file": path, "crop": (x, y, size), "hex": hex_value, "pixmap": pil_to_pixmap(region)}
        self.msgbox.setText("Replaced")
        self.save_message.setText("")
        self._show_pending_replace()

    def save(self):
        if self.card is None or self.card["variant"] != "mix":
            return
        state = self.card["recipe"]["verification_state"]
        if self.pending is None or self.pending == "keep":
            args = {"state": "keep" if self.pending == "keep" else (state or "keep"), "photo": None, "crop": None}
        else:
            args = {"state": "replace", "photo": self.pending["file"], "crop": self.pending["crop"]}
        self.save_button.setEnabled(False)
        self.save_button.setText("Saving…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            with database.connection(self.context.db_path) as conn:
                cards.record_decision(conn, self.number, args["state"], self.photos_dir(),
                                      photo=args["photo"], crop=args["crop"])
        except cards.CardError as exc:
            self._save_failed(str(exc))
            return
        except sqlite3.Error as exc:
            self._save_failed(f"The card was not saved: {exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.load()
        self.save_message.setText("Card saved")

    def _save_failed(self, message):
        self.save_button.setEnabled(True)
        self.save_button.setText("Save this card")
        self.save_message.setText(message[0].upper() + message[1:])

    # ----- export --------------------------------------------------------------------------------------------------------
    def export(self, force):
        try:
            with database.connection(self.context.db_path) as conn:
                result = cards.export_card(conn, self.number, self.cards_dir(), self.photos_dir(), force=force)
        except cards.CardError as exc:
            self.export_message.setText(str(exc))
            return
        except (OSError, sqlite3.Error) as exc:
            self.export_message.setText(f"The PDF was not written: {exc}")
            return
        message = result["message"]
        if result["written"]:
            self.load()
        self.export_message.setText(message)

    def open_pdf(self):
        state = self.card["state"] if self.card else None
        if state:
            self._open_path(self.cards_dir() / state["filename"])

    # ----- seams ------------------------------------------------------------------------------------------------------------
    def _choose_photo(self):
        return QFileDialog.getOpenFileName(self, "Choose a photograph", "", PHOTO_FILTER)[0]

    def _run_dialog(self, dialog):
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _open_path(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
