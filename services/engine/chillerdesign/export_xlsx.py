"""Excel export of the BOQ with live formulas (openpyxl)."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def boq_workbook(boq: dict, project_name: str = "") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "BOQ"
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DDE7F0")
    ws.append([f"Bill of Quantities - {project_name}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Currency: {boq['currency']}"
               + ("   |   PLACEHOLDER RATES: replace with your own rate list" if boq.get("placeholder_rates") else "")])
    ws.append([])
    headers = ["Item", "Description", "Unit", "Qty", "Supply rate", "Install rate", "Unit rate", "Amount", "Basis"]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        ws.cell(row=4, column=c).font = bold
        ws.cell(row=4, column=c).fill = head_fill
    row = 5
    subtotal_cells = []
    for s_i, sec in enumerate(boq["sections"], start=1):
        ws.cell(row=row, column=2, value=sec["label"]).font = bold
        row += 1
        first = row
        for l_i, line in enumerate(sec["lines"], start=1):
            ws.cell(row=row, column=1, value=f"{s_i}.{l_i}")
            ws.cell(row=row, column=2, value=line["description"])
            ws.cell(row=row, column=3, value=line["unit"])
            ws.cell(row=row, column=4, value=line["qty"])
            if line["key"] == "tc":
                # percentage of all previous section subtotals
                ws.cell(row=row, column=5, value=0)
                ws.cell(row=row, column=6, value=f"=({'+'.join(subtotal_cells) or 0})/100")
            else:
                ws.cell(row=row, column=5, value=line["supply_rate"])
                ws.cell(row=row, column=6, value=line["install_rate"])
            ws.cell(row=row, column=7, value=f"=E{row}+F{row}")
            ws.cell(row=row, column=8, value=f"=D{row}*G{row}")
            ws.cell(row=row, column=9, value=line["basis"])
            row += 1
        ws.cell(row=row, column=2, value=f"Subtotal {sec['label']}").font = bold
        ws.cell(row=row, column=8, value=f"=SUM(H{first}:H{row - 1})").font = bold
        subtotal_cells.append(f"H{row}")
        row += 2
    ws.cell(row=row, column=2, value="Total before contingency").font = bold
    ws.cell(row=row, column=8, value="=" + "+".join(subtotal_cells)).font = bold
    tot_row = row
    row += 1
    ws.cell(row=row, column=2, value="Contingency %")
    ws.cell(row=row, column=4, value=boq["contingency_pct"])
    ws.cell(row=row, column=8, value=f"=H{tot_row}*D{row}/100")
    row += 1
    ws.cell(row=row, column=2, value="GRAND TOTAL").font = Font(bold=True, size=12)
    ws.cell(row=row, column=8, value=f"=H{tot_row}+H{row - 1}").font = Font(bold=True, size=12)
    widths = [7, 60, 7, 10, 12, 12, 12, 14, 60]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for r in ws.iter_rows(min_row=5, min_col=4, max_col=8):
        for c in r:
            c.number_format = "#,##0.00"
            c.alignment = Alignment(horizontal="right")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
