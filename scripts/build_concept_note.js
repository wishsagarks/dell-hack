// Builds submission/concept-note.docx from concept-note.md (one A4 page).
const fs = require('fs');
const path = require('path');
const { Document, Packer, Paragraph, TextRun, AlignmentType, BorderStyle } = require('docx');

const md = fs.readFileSync(path.join(__dirname, '..', 'concept-note.md'), 'utf8');
const lines = md.split('\n').map(l => l.trim()).filter(Boolean);
const title = lines[0].replace(/^#\s*/, '');
const sections = [];
for (const l of lines.slice(1)) {
  if (l.startsWith('## ')) sections.push({ heading: l.slice(3), body: [] });
  else sections[sections.length - 1].body.push(l);
}
const FONT = 'Arial';
const children = [
  new Paragraph({
    alignment: AlignmentType.LEFT,
    spacing: { after: 60 },
    children: [new TextRun({ text: title, font: FONT, size: 30, bold: true, color: '1F3A5F' })],
  }),
  new Paragraph({
    spacing: { after: 200 },
    border: { bottom: { style: BorderStyle.SINGLE, size: 6, color: '1F3A5F', space: 4 } },
    children: [new TextRun({ text: 'Dell Technologies Buildathon · Track 2: AI for Bharat · Category: IT', font: FONT, size: 20, color: '555555' })],
  }),
];
for (const s of sections) {
  children.push(new Paragraph({
    spacing: { before: 200, after: 80 }, keepNext: true,
    children: [new TextRun({ text: s.heading, font: FONT, size: 24, bold: true, color: '1F3A5F' })],
  }));
  for (const b of s.body) {
    const runs = [];
    // Bold the track label at the start of section 1.
    const m = b.match(/^(Track 2 · AI for Bharat \(IT\)\.)(.*)$/);
    if (m) { runs.push(new TextRun({ text: m[1], font: FONT, size: 22, bold: true })); runs.push(new TextRun({ text: m[2], font: FONT, size: 22 })); }
    else runs.push(new TextRun({ text: b, font: FONT, size: 22 }));
    children.push(new Paragraph({ spacing: { after: 120, line: 300 }, children: runs }));
  }
}
const doc = new Document({
  creator: 'Team Sahayak', title,
  styles: { default: { document: { run: { font: FONT, size: 22 } } } },
  sections: [{ properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } }, children }],
});
Packer.toBuffer(doc).then(buf => {
  const out = path.join(__dirname, '..', 'submission', 'concept-note.docx');
  fs.writeFileSync(out, buf);
  console.log('wrote', out);
});
