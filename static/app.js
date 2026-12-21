// Abas da home + busca + ordenação + prévia em vídeo no hover.
(function () {
  "use strict";
  var grade = document.getElementById("grade");
  var busca = document.getElementById("busca");
  var ordenar = document.getElementById("ordenar");
  var vazio = document.getElementById("vazio");
  var secaoOfertas = document.getElementById("ofertas");
  var secaoCupons = document.getElementById("cupons");
  var abaAtual = "destaques";
  var cards = grade
    ? Array.prototype.slice.call(grade.querySelectorAll(".card"))
    : [];

  function aplicar() {
    if (!grade) return;
    var termo = busca.value.trim().toLowerCase();
    var visiveis = 0;
    cards.forEach(function (card) {
      var okAba =
        abaAtual === "destaques"
          ? card.dataset.historico === "1" ||
            parseInt(card.dataset.desconto, 10) >= 75
          : card.dataset.plataforma === abaAtual;
      // Nas páginas de área não há abas: mostra tudo da página.
      if (!document.querySelector(".abas")) okAba = true;
      var okBusca = !termo || card.dataset.titulo.indexOf(termo) !== -1;
      var mostrar = okAba && okBusca;
      card.style.display = mostrar ? "" : "none";
      if (mostrar) visiveis += 1;
    });
    vazio.hidden = visiveis !== 0;
  }

  function reordenar() {
    if (!grade) return;
    var criterio = ordenar.value;
    cards
      .slice()
      .sort(function (a, b) {
        if (criterio === "preco") {
          return parseFloat(a.dataset.preco) - parseFloat(b.dataset.preco);
        }
        return (
          parseInt(b.dataset.desconto, 10) - parseInt(a.dataset.desconto, 10) ||
          parseFloat(a.dataset.preco) - parseFloat(b.dataset.preco)
        );
      })
      .forEach(function (card) {
        grade.appendChild(card);
      });
  }

  document.querySelectorAll(".aba").forEach(function (botao) {
    botao.addEventListener("click", function () {
      document.querySelectorAll(".aba").forEach(function (b) {
        b.classList.remove("ativa");
        b.setAttribute("aria-selected", "false");
      });
      botao.classList.add("ativa");
      botao.setAttribute("aria-selected", "true");
      abaAtual = botao.dataset.aba;
      var ehCupons = abaAtual === "cupons";
      if (secaoCupons) secaoCupons.hidden = !ehCupons;
      if (grade) grade.style.display = ehCupons ? "none" : "";
      if (vazio && ehCupons) vazio.hidden = true;
      if (!ehCupons) aplicar();
    });
  });
  if (busca) busca.addEventListener("input", aplicar);
  if (ordenar) ordenar.addEventListener("change", reordenar);
  aplicar();

  // Prévia em vídeo: carrega só no hover/foco/toque, nunca no load.
  var reduzMovimento = window.matchMedia(
    "(prefers-reduced-motion: reduce)"
  ).matches;
  document.querySelectorAll(".midia[data-video]").forEach(function (midia) {
    var video = null;
    function tocar() {
      if (reduzMovimento) return;
      if (!video) {
        video = document.createElement("video");
        video.muted = true;
        video.loop = true;
        video.playsInline = true;
        video.preload = "none";
        video.setAttribute("aria-hidden", "true");
        video.src = midia.dataset.video;
        midia.appendChild(video);
      }
      midia.classList.add("tocando");
      var promessa = video.play();
      if (promessa && promessa.catch) promessa.catch(function () {});
    }
    function parar() {
      midia.classList.remove("tocando");
      if (video) video.pause();
    }
    midia.addEventListener("mouseenter", tocar);
    midia.addEventListener("mouseleave", parar);
    midia.addEventListener("focus", tocar);
    midia.addEventListener("blur", parar);
    midia.addEventListener("click", function () {
      if (midia.classList.contains("tocando")) parar();
      else tocar();
    });
    midia.addEventListener("keydown", function (evento) {
      if (evento.key === "Enter" || evento.key === " ") {
        evento.preventDefault();
        if (midia.classList.contains("tocando")) parar();
        else tocar();
      }
    });
  });

  document.querySelectorAll(".botao-copiar").forEach(function (botao) {
    botao.addEventListener("click", function () {
      var codigo = botao.dataset.codigo;
      function feedback() {
        var original = botao.textContent;
        botao.textContent = "Cupom copiado! ✔";
        setTimeout(function () {
          botao.textContent = original;
        }, 2000);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(codigo).then(feedback, feedback);
      } else {
        feedback();
      }
    });
  });
})();
