import { renderToStaticMarkup } from "react-dom/server";
import FeeBill from "./FeeBill";

/* Prints many bills in one print job, one bill per A4 page. */
export const printAllBills = (fees, school, termLabel) => {
  if (!fees?.length) return true;
  const win = window.open("", "_blank", "width=900,height=1000");
  if (!win) return false;

  const pages = fees
    .map((fee) =>
      `<section class="bill-page">${renderToStaticMarkup(
        <FeeBill fee={fee} school={school} termLabel={termLabel} />
      )}</section>`
    )
    .join("");

  win.document.open();
  win.document.write(
    `<!doctype html><html><head><meta charset="utf-8"><title>Fee bills</title>
     <style>
       @page{size:A4;margin:10mm}
       body{margin:0;padding:0}
       .bill-page{page-break-after:always;break-after:page}
       .bill-page:last-of-type{page-break-after:auto;break-after:auto}
       .fb-sheet{border:none!important;max-width:none!important}
     </style></head><body>${pages}
     <script>window.onload=function(){window.print()}</script></body></html>`
  );
  win.document.close();
  return true;
};
