// Promptfoo 0.126's viewer calls listen(port) without a host option.
// Restrict this viewer process to loopback without modifying its dependencies.
const net = require("node:net");
const listen = net.Server.prototype.listen;

net.Server.prototype.listen = function (port, ...args) {
  if (typeof port !== "number") {
    throw new Error("Unexpected viewer listener; refusing a non-loopback bind");
  }
  return listen.call(this, { port, host: "127.0.0.1" }, ...args);
};
