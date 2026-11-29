const catalogue = document.querySelector('#publication-list');
const studyControls = document.querySelector('.study-controls');
const query = document.querySelector('#study-query');
const order = document.querySelector('#study-order');
const status = document.querySelector('#study-count');
const morePublications = document.querySelector('#more-publications');
let moreWasOpen = null;
const studies = [...document.querySelectorAll('#publication-list .study')].map((item) => ({
  item,
  originalList: item.parentElement,
  year: Number(item.dataset.year),
  title: item.querySelector('h3').textContent,
  text: item.textContent.toLocaleLowerCase(),
}));

function filterStudies() {
  const terms = query.value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  let visible = 0;
  for (const study of studies) {
    const matches = terms.every((term) => study.text.includes(term));
    study.item.hidden = !matches;
    visible += Number(matches);
  }
  if (morePublications && order.value === 'citations' && terms.length) {
    moreWasOpen ??= morePublications.open;
    morePublications.hidden = !morePublications.querySelector('.study:not([hidden])');
    morePublications.open = !morePublications.hidden;
  } else if (morePublications && order.value === 'citations' && moreWasOpen !== null) {
    morePublications.hidden = false;
    morePublications.open = moreWasOpen;
    moreWasOpen = null;
  }
  status.textContent = visible ? `${visible} ${visible === 1 ? 'study' : 'studies'}` : 'No studies match your search.';
}

if (catalogue && studyControls && studies.length) {
  const citationGroups = [...catalogue.children];
  const yearList = document.createElement('ul');
  yearList.className = 'study-list';
  catalogue.append(yearList);
  const chronologically = [...studies].sort((a, b) => b.year - a.year || a.title.localeCompare(b.title));

  function sortStudies() {
    const byYear = order.value === 'year';
    for (const study of byYear ? chronologically : studies) {
      const list = byYear ? yearList : study.originalList;
      list.append(study.item);
    }
    for (const group of citationGroups) {
      group.hidden = byYear;
    }
    yearList.hidden = !byYear;
    filterStudies();
  }

  studyControls.hidden = false;
  query.addEventListener('input', filterStudies);
  order.addEventListener('change', sortStudies);
  sortStudies();
}

const track = document.querySelector('#featured-work');
const controls = document.querySelector('.work-controls');

if (track && controls && track.children.length > 1) {
  const cards = [...track.children];
  const position = controls.querySelector('.work-position');
  const [previous, next] = controls.querySelectorAll('button');

  function getTrackPosition() {
    const step = cards[1].getBoundingClientRect().left - cards[0].getBoundingClientRect().left;
    return {
      step,
      first: Math.round(track.scrollLeft / step),
      visible: Math.max(1, Math.round(track.clientWidth / step)),
    };
  }

  function updateControls() {
    const { first, visible } = getTrackPosition();
    const last = Math.min(cards.length, first + visible);
    const range = visible === 1 ? last : `${first + 1}–${last}`;
    const label = `${range} of ${cards.length}`;
    if (position.textContent !== label) {
      position.textContent = label;
    }
    previous.setAttribute('aria-disabled', String(track.scrollLeft <= 1));
    next.setAttribute('aria-disabled', String(track.scrollLeft + track.clientWidth >= track.scrollWidth - 1));
  }

  for (const button of [previous, next]) {
    button.addEventListener('click', () => {
      if (button.getAttribute('aria-disabled') === 'true') {
        return;
      }
      const { step, first, visible } = getTrackPosition();
      track.scrollTo({ left: step * (first + visible * Number(button.dataset.direction)) });
    });
  }

  controls.hidden = false;
  track.addEventListener('scroll', updateControls, { passive: true });
  new ResizeObserver(updateControls).observe(track);
  updateControls();
}
