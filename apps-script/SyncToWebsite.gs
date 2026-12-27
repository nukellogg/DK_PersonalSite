// ---- Website Data Sync ----
// Reads publication, photo, and USAID data from Google Sheets,
// then commits updated JSON files to GitHub in a single commit.
// The push triggers the Azure deploy workflow automatically.

var REPO = 'nukellogg/DK_PersonalSite';
var BRANCH = 'master';
var USAID_SHEET_ID = '1sd3qFDIvT7_p2jcP6QtosGVKPH4de3jk1ZC8XEESIb0';

// Adds a "Website" menu to the spreadsheet toolbar
function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Website')
    .addItem('Push to website now', 'pushToWebsite')
    .addToUi();
}

// Called automatically on edit (installable trigger, with 5-min debounce)
function onSheetChange() {
  var props = PropertiesService.getScriptProperties();
  var lastRun = props.getProperty('LAST_RUN');
  var now = new Date().getTime();
  if (lastRun && (now - parseInt(lastRun)) < 300000) return;
  props.setProperty('LAST_RUN', now.toString());
  pushToWebsite();
}

// Main function: read all sheets, commit JSON to GitHub
function pushToWebsite() {
  var token = PropertiesService.getScriptProperties().getProperty('GITHUB_TOKEN');
  if (!token) {
    SpreadsheetApp.getUi().alert('GITHUB_TOKEN not set. Go to Extensions > Apps Script > Project Settings > Script Properties and add it.');
    return;
  }

  var mainSS = SpreadsheetApp.getActiveSpreadsheet();
  var pubRows = stripHeader(mainSS.getSheetByName('Publications').getDataRange().getValues());
  // Only the five columns the site uses (Album, Date, URL, Group, Location). Hosting status stays private.
  var photoRows = stripHeader(mainSS.getSheetByName('Photos').getDataRange().getValues()).map(function(r) { return r.slice(0, 5); });

  var usaidSS = SpreadsheetApp.openById(USAID_SHEET_ID);
  var docsRows = stripHeader(usaidSS.getSheetByName('Documents-Media').getDataRange().getValues());
  var alumniRows = stripHeader(usaidSS.getSheetByName('Alumni').getDataRange().getValues());

  var files = {
    'data/research.json': JSON.stringify(pubRows),
    'data/photos.json': JSON.stringify(photoRows),
    'data/usaid-docs.json': JSON.stringify(docsRows),
    'data/usaid-alumni.json': JSON.stringify(alumniRows)
  };

  commitToGitHub(token, files, 'Update site data from Google Sheets');
  SpreadsheetApp.getActiveSpreadsheet().toast('Website data pushed! Deploy will start in ~1 minute.', 'Website Sync', 5);
}

function stripHeader(values) {
  return values.slice(1);
}

// Creates a single GitHub commit with all changed files
function commitToGitHub(token, files, message) {
  var base = 'https://api.github.com/repos/' + REPO;
  var headers = {
    'Authorization': 'Bearer ' + token,
    'Accept': 'application/vnd.github.v3+json',
    'User-Agent': 'Google-Apps-Script'
  };
  var opts = {headers: headers, muteHttpExceptions: true};

  // Get current HEAD
  var ref = JSON.parse(UrlFetchApp.fetch(base + '/git/ref/heads/' + BRANCH, opts).getContentText());
  var headSha = ref.object.sha;

  // Get current tree
  var commit = JSON.parse(UrlFetchApp.fetch(base + '/git/commits/' + headSha, opts).getContentText());
  var treeSha = commit.tree.sha;

  // Create blobs and build tree entries
  var treeItems = [];
  for (var path in files) {
    var blobResp = UrlFetchApp.fetch(base + '/git/blobs', {
      method: 'post',
      headers: headers,
      contentType: 'application/json',
      payload: JSON.stringify({content: files[path], encoding: 'utf-8'}),
      muteHttpExceptions: true
    });
    var blobSha = JSON.parse(blobResp.getContentText()).sha;
    treeItems.push({path: path, mode: '100644', type: 'blob', sha: blobSha});
  }

  // Create new tree
  var newTree = JSON.parse(UrlFetchApp.fetch(base + '/git/trees', {
    method: 'post',
    headers: headers,
    contentType: 'application/json',
    payload: JSON.stringify({base_tree: treeSha, tree: treeItems}),
    muteHttpExceptions: true
  }).getContentText());

  // Create commit
  var newCommit = JSON.parse(UrlFetchApp.fetch(base + '/git/commits', {
    method: 'post',
    headers: headers,
    contentType: 'application/json',
    payload: JSON.stringify({message: message, tree: newTree.sha, parents: [headSha]}),
    muteHttpExceptions: true
  }).getContentText());

  // Update branch ref
  UrlFetchApp.fetch(base + '/git/refs/heads/' + BRANCH, {
    method: 'post',
    headers: headers,
    contentType: 'application/json',
    payload: JSON.stringify({sha: newCommit.sha}),
    muteHttpExceptions: true
  });
}
