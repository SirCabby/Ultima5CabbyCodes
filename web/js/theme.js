/* Light or dark, before the page is first drawn: as chosen with the page's ◐ button, else as the system has it.
   (app.js keeps it in step from then on.) */
(function () {
  'use strict';
  var choice = null;
  try {
    choice = window.localStorage.getItem('u5map.theme');
  } catch (e) {
    choice = null;
  }
  var light = choice ? choice === 'light' : window.matchMedia('(prefers-color-scheme: light)').matches;
  document.documentElement.setAttribute('data-theme', light ? 'light' : 'dark');
}());
