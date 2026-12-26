import { createApp } from "vue";

import "./styles/main.css";
import App from "./App.vue";
import { buildRouter } from "./router";

createApp(App).use(buildRouter()).mount("#app");
