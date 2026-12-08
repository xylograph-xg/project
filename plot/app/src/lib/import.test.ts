import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import { parseProject } from './export';
import { datasetFromTable, inspectFile } from './parse';

async function readText(name: string, text: string, firstRowHeader = true) {
  const [sheet] = await inspectFile(new File([text], name), firstRowHeader);
  return datasetFromTable(sheet.read(), 'd');
}

describe('Workbook import', () => {
  it.each(['xlsx', 'xls', 'xlsm', 'xlsb', 'ods', 'fods'] as const)(
    'reads both %s worksheets and preserves measured values, dates and text IDs', async (bookType) => {
      const book = XLSX.utils.book_new();
      const id = '12345678901234567890';
      // The serial includes a half day so a date-only conversion would lose information.
      const leapDayNoon = 45351.5;
      const first = XLSX.utils.aoa_to_sheet([
        ['样品', '登记日期', '记录号', '强度'], ['0007', leapDayNoon, id, 0.125],
      ]);
      first.B2.z = 'm/d/yy';
      XLSX.utils.book_append_sheet(book, first, '光谱');
      XLSX.utils.book_append_sheet(book, XLSX.utils.aoa_to_sheet([['t', 'I'], [0, 3], [2, 1.5]]), '余辉');
      const buffer = XLSX.write(book, { type: 'array', bookType });
      const sheets = await inspectFile({ name: `记录.${bookType}`, buffer }, true);
      expect(sheets.map(({ sheet }) => sheet)).toEqual(['光谱', '余辉']);
      expect(datasetFromTable(sheets[1].read(), 'b')).toMatchObject({
        name: '记录 · 余辉', columns: ['t', 'I'], rows: [[0, 3], [2, 1.5]],
      });
      expect(datasetFromTable(sheets[0].read(), 'a')).toMatchObject({
        name: '记录 · 光谱', columns: ['样品', '登记日期', '记录号', '强度'],
        rows: [['0007', 45351.5, id, 0.125]],
      });
    },
  );
});

describe('Delimited and JSON import', () => {
  it.each([['csv', ','], ['csv', ';'], ['tsv', '\t'], ['tab', '\t'], ['txt', '|']])(
    'reads a two-column %s with delimiter %j and a trailing line ending', async (ext, delimiter) => {
      const text = ['Date', 'Note'].join(delimiter) + '\r\n' +
        ['2024-02-29', `"left${delimiter}right"`].join(delimiter) + '\r\n';
      expect(await readText('input.' + ext, text)).toMatchObject({
        columns: ['Date', 'Note'], rows: [['2024-02-29', `left${delimiter}right`]],
      });
    },
  );

  it.each(['le', 'be'])('reads Chinese fields in BOM-marked UTF-16%s text', async (order) => {
    const text = '\ufeff波长\t强度\r\n550\t1.25\r\n';
    const buffer = new ArrayBuffer(text.length * 2);
    const view = new DataView(buffer);
    for (let i = 0; i < text.length; i++) view.setUint16(i * 2, text.charCodeAt(i), order === 'le');
    const [sheet] = await inspectFile({ name: '光谱.tsv', buffer }, true);
    expect(datasetFromTable(sheet.read(), 'd')).toMatchObject({ columns: ['波长', '强度'], rows: [[550, 1.25]] });
  });

  it('reads JSON records with missing and nested values and keeps their own headers', async () => {
    const records = [{ sample: '0001', meta: { band: 'green' } }, { y: 2.5, sample: '10' }];
    expect(await readText('samples.json', JSON.stringify(records), false)).toMatchObject({
      columns: ['sample', 'meta', 'y'], textColumns: [0],
      rows: [['0001', '{"band":"green"}', null], ['10', null, 2.5]],
    });
  });

  it('reads a JSON matrix without headers and preserves exact long integer strings', async () => {
    expect(await readText('pairs.json', '[["12345678901234567890",0],[1,2.5]]', false)).toMatchObject({
      columns: ['Col1', 'Col2'], textColumns: [0], rows: [['12345678901234567890', 0], ['1', 2.5]],
    });
  });

  it.each([['rows.json', '{}'], ['rows.json', '[["A"],{}]'], ['rows.csv', 'x,y\n1,"unclosed']])(
    'rejects malformed %s table input %j', async (name, text) => {
      await expect(readText(name, text)).rejects.toThrow();
    },
  );
});

describe('Project input', () => {
  const project = { app: 'sciplot', version: 3, datasets: [], charts: [] };
  it.each([
    { ...project, version: 999 },
    { ...project, datasets: [{ id: 'd', name: 'd', columns: [], rows: null }] },
    { ...project, charts: [{ spectrumFits: [{ seriesId: 's', shape: 'gaussian', count: -1 }] }] },
    { ...project, charts: [{ spectralAxisPreference: { direction: 'typo', density: false } }] },
  ])('rejects an invalid project instead of loading it', (file) => {
    expect(() => parseProject(JSON.stringify(file))).toThrow();
  });
});
