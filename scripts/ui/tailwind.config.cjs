module.exports = {
  content: [
    "../../apps/api/img_classifier_api/templates/**/*.html",
    "../../apps/api/img_classifier_api/routers/*.py",
    "../../apps/api/img_classifier_api/static/js/**/*.js",
  ],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui"] },
    },
  },
  plugins: [require("daisyui")],
  daisyui: { themes: ["business"] },
};
