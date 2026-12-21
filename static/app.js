// Filtro por plataforma + busca + ordenação, tudo no cliente.
(function () {
  "use strict";
  var grade = document.getElementById("grade");
  var cards = Array.prototype.slice.call(grade.querySelectorAll(".card"));
  var busca = document.getElementById("busca");
  var ordenar = document.getElementById("ordenar");
  var vazio = document.getElementById("vazio");
  var plataformaAtual = "Todas";

  function aplicar() {
    var termo = busca.value.trim().toLowerCase();
    var visiveis = 0;
    cards.forEach(function (card) {
      var okPlataforma =
        plataformaAtual === "Todas" || card.dataset.plataforma === plataformaAtual;
      var okBusca = !termo || card.dataset.titulo.indexOf(termo) !== -1;
      var mostrar = okPlataforma && okBusca;
      card.style.display = mostrar ? "" : "none";
      if (mostrar) visiveis += 1;
    });
    vazio.hidden = visiveis !== 0;
  }

  function reordenar() {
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

  document.querySelectorAll(".filtro").forEach(function (botao) {
    botao.addEventListener("click", function () {
      document.querySelectorAll(".filtro").forEach(function (b) {
        b.classList.remove("ativo");
      });
      botao.classList.add("ativo");
      plataformaAtual = botao.dataset.plataforma;
      aplicar();
    });
  });
  busca.addEventListener("input", aplicar);
  ordenar.addEventListener("change", reordenar);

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
