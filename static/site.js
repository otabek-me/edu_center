(() => {
  const root = document.documentElement;
  const button = document.querySelector(".theme-toggle");
  const menuButton = document.querySelector(".menu-toggle");
  const navigation = document.querySelector("#primary-nav");
  const adminMenuButton = document.querySelector(".admin-menu-toggle");
  const adminSidebar = document.querySelector(".admin-sidebar");

  try {
    const savedTheme = localStorage.getItem("educenter-theme");
    if (savedTheme === "light" || savedTheme === "dark") {
      root.dataset.theme = savedTheme;
    } else if (window.matchMedia("(prefers-color-scheme: dark)").matches) {
      root.dataset.theme = "dark";
    }
  } catch {
    root.dataset.theme = "light";
  }

  if (button) {
    button.addEventListener("click", () => {
      const nextTheme = root.dataset.theme === "dark" ? "light" : "dark";
      root.dataset.theme = nextTheme;
      try {
        localStorage.setItem("educenter-theme", nextTheme);
      } catch {
        root.dataset.theme = nextTheme;
      }
    });
  }

  if (menuButton && navigation) {
    menuButton.addEventListener("click", () => {
      const expanded = menuButton.getAttribute("aria-expanded") === "true";
      menuButton.setAttribute("aria-expanded", String(!expanded));
      navigation.classList.toggle("is-open", !expanded);
    });
  }

  if (adminMenuButton && adminSidebar) {
    adminMenuButton.addEventListener("click", () => {
      const expanded = adminMenuButton.getAttribute("aria-expanded") === "true";
      adminMenuButton.setAttribute("aria-expanded", String(!expanded));
      adminSidebar.classList.toggle("is-open", !expanded);
    });

    document.addEventListener("click", (event) => {
      if (
        window.innerWidth <= 680 &&
        adminSidebar.classList.contains("is-open") &&
        !adminSidebar.contains(event.target) &&
        !adminMenuButton.contains(event.target)
      ) {
        adminSidebar.classList.remove("is-open");
        adminMenuButton.setAttribute("aria-expanded", "false");
      }
    });
  }
})();
