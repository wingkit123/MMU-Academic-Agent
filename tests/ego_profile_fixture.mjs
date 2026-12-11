// Model only the DOM queries on the fetched profile. The bridge still validates every link.
globalThis.document = {};

function fakeProfileResponse({id, otherId = id, key, duplicate = false, malformedCourse = false, url = INPUT.origin + "/user/profile.php", forum = true, courseIds = []}) {
  const anchor = href => ({getAttribute: () => href});
  const profileLinks = forum ? [
    anchor("/mod/forum/user.php?id=" + id),
    anchor("/mod/forum/user.php?id=" + otherId + "&mode=discussions"),
  ] : [];
  for (const courseUserId of courseIds) profileLinks.push(anchor("/user/view.php?id=" + courseUserId + "&course=16520"));
  if (malformedCourse) profileLinks.push(anchor("/user/view.php?id=" + id + "&course=invalid"));
  if (duplicate) profileLinks.push(profileLinks[0]);
  const tree = {querySelectorAll: () => profileLinks};
  const content = {
    querySelectorAll: selector => selector === ".profile_tree"
      ? [tree] : [anchor("/login/logout.php?sesskey=" + key)],
  };
  globalThis.document = {
    createElement: tag => {
      if (tag !== "template") throw Error("expected inert template");
      return {content};
    },
  };
  return {ok:true, status:200, url, headers:{get:() => "text/html; charset=utf-8"}, text:async() => "<html></html>"};
}

const fixtureTimeout = globalThis.setTimeout;
globalThis.setTimeout = (callback, delay, ...args) => {
  const timer = fixtureTimeout(callback, delay, ...args);
  return delay === 30000 ? timer.unref() : timer;
};
