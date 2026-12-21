document.addEventListener("DOMContentLoaded", () => {
  const signUpButton = document.getElementById("signUp");
  const signInButton = document.getElementById("signIn");
  const container = document.getElementById("container");
  if (!signUpButton || !signInButton || !container) return;

  const syncHash = (hash) => {
    if (window.location.hash === hash) return;
    const nextUrl = `${window.location.pathname}${window.location.search}${hash}`;
    window.history.replaceState(null, "", nextUrl);
  };

  signUpButton.addEventListener("click", () => {
    container.classList.add("right-panel-active");
    syncHash("#signup");
  });

  signInButton.addEventListener("click", () => {
    container.classList.remove("right-panel-active");
    syncHash("");
  });
});
