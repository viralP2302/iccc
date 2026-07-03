import type * as ExcelJSType from "exceljs";

export type XlsxColumn = { header: string; key: string; width?: number };

export type XlsxSheet = {
  name: string;
  columns: XlsxColumn[];
  rows: Array<Record<string, string | number | null | undefined>>;
  /** Optional section title rendered as a merged banner above the header row. */
  title?: string;
};

const HEADER_FILL = "FFEFF3EA"; // soft brand-tinted grey
const TITLE_FILL = "FF5F9200"; // brand green

/** Build and download a styled multi-tab .xlsx workbook. */
export async function downloadXlsx(filename: string, sheets: XlsxSheet[]) {
  const mod = (await import("exceljs")) as unknown as { default?: typeof ExcelJSType } & typeof ExcelJSType;
  const ExcelJS: typeof ExcelJSType = mod.default ?? mod;
  const workbook = new ExcelJS.Workbook();
  workbook.creator = "ICCC Application Review";
  workbook.created = new Date();

  for (const sheet of sheets) {
    // Excel worksheet names are capped at 31 chars and can't contain \ / ? * [ ] :
    const safeName = sheet.name.replace(/[\\/?*[\]:]/g, " ").slice(0, 31) || "Sheet";
    const ws = workbook.addWorksheet(safeName);

    // Set column keys + widths only (no auto-header, so a title row isn't clobbered).
    ws.columns = sheet.columns.map((c) => ({ key: c.key, width: c.width ?? 22 }));

    if (sheet.title) {
      const titleRow = ws.addRow([sheet.title]);
      titleRow.font = { bold: true, size: 13, color: { argb: "FFFFFFFF" } };
      titleRow.height = 22;
      titleRow.getCell(1).alignment = { vertical: "middle" as const };
      titleRow.getCell(1).fill = { type: "pattern" as const, pattern: "solid" as const, fgColor: { argb: TITLE_FILL } };
      ws.mergeCells(titleRow.number, 1, titleRow.number, Math.max(1, sheet.columns.length));
    }

    const headerRow = ws.addRow(sheet.columns.map((c) => c.header));
    headerRow.font = { bold: true };
    headerRow.alignment = { vertical: "middle" as const };
    headerRow.border = { bottom: { style: "thin" as const, color: { argb: "FFCBD5E1" } } };
    headerRow.eachCell((cell) => {
      cell.fill = { type: "pattern" as const, pattern: "solid" as const, fgColor: { argb: HEADER_FILL } };
    });
    const headerRowNumber = headerRow.number;

    for (const row of sheet.rows) {
      const added = ws.addRow(row);
      added.alignment = { vertical: "top" as const, wrapText: true };
    }

    ws.views = [{ state: "frozen" as const, ySplit: headerRowNumber }];
    ws.autoFilter = {
      from: { row: headerRowNumber, column: 1 },
      to: { row: headerRowNumber, column: sheet.columns.length },
    };
  }

  const buffer = await workbook.xlsx.writeBuffer();
  const blob = new Blob([buffer as BlobPart], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename.endsWith(".xlsx") ? filename : `${filename}.xlsx`;
  link.click();
  URL.revokeObjectURL(url);
}
