import { dayLabel, formatSegments, initials, listTime, splitOptions } from './chat-format';

describe('chat format', () => {
  it('reads WhatsApp bold, italic and strike markers', () => {
    expect(formatSegments('1 x *14.2 kg* _today_ ~900~')).toEqual([
      { text: '1 x ', style: 'plain' },
      { text: '14.2 kg', style: 'bold' },
      { text: ' ', style: 'plain' },
      { text: 'today', style: 'italic' },
      { text: ' ', style: 'plain' },
      { text: '900', style: 'strike' },
    ]);
  });

  it('leaves markers inside words and lone markers alone', () => {
    for (const body of ['a_b_c@x.com', '2*3*4', 'press * to continue', '<b>hi</b>']) {
      expect(formatSegments(body)).toEqual([{ text: body, style: 'plain' }]);
    }
  });

  it('names today and yesterday', () => {
    const now = new Date(2026, 11, 31, 18, 0);
    const at = (day: number) => new Date(2026, 11, day, 9, 5).toISOString();
    expect(dayLabel(at(31), now)).toBe('Today');
    expect(dayLabel(at(30), now)).toBe('Yesterday');
    expect(dayLabel(at(1), now)).toContain('2026');
    expect(listTime(at(31), now)).toMatch(/9:05/);
    expect(listTime(at(30), now)).toBe('Yesterday');
  });

  it('takes initials from a name, and none from a bare number', () => {
    expect(initials('meena devi rao')).toBe('MD');
    expect(initials(null)).toBe('');
  });
});

describe('splitOptions', () => {
  it('takes the menu choices off the end of a message', () => {
    expect(splitOptions('Choose\n▫️ English\n▫️ हिन्दी')).toEqual({
      text: 'Choose',
      options: ['English', 'हिन्दी'],
    });
  });

  it('leaves an ordinary message alone', () => {
    expect(splitOptions('▫️ first\nthen words')).toEqual({
      text: '▫️ first\nthen words',
      options: [],
    });
  });
});
