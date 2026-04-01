(function () {
  var tableState = {};

  function normalize(text) {
    return (text || "").toString().trim().toLowerCase();
  }

  function getFilterState() {
    var searchInput = document.getElementById("customerSearch");
    var decisionFilter = document.getElementById("decisionFilter");

    return {
      keyword: normalize(searchInput ? searchInput.value : ""),
      decisionValue: decisionFilter ? decisionFilter.value : "ALL",
    };
  }

  function rowMatchesFilter(row, filterState) {
    var customerId = normalize(row.getAttribute("data-customer-id"));
    var decision = row.getAttribute("data-decision") || "";

    var searchMatch = !filterState.keyword || customerId.indexOf(filterState.keyword) !== -1;
    var decisionMatch =
      filterState.decisionValue === "ALL" || decision === filterState.decisionValue;

    return searchMatch && decisionMatch;
  }

  function getTableId(table, index) {
    return table.getAttribute("data-table-id") || "decision-table-" + index;
  }

  function initializeTableState(tableId) {
    if (!tableState[tableId]) {
      tableState[tableId] = {
        page: 1,
        pageSize: 5,
      };
    }
    return tableState[tableId];
  }

  function updatePaginationStatus(pager, state, totalRecords, start, end, totalPages) {
    var prevButton = pager.querySelector(".pagination-btn[data-action='prev']");
    var nextButton = pager.querySelector(".pagination-btn[data-action='next']");
    var status = pager.querySelector(".pagination-status");
    var sizeSelect = pager.querySelector(".pagination-size-select");

    if (sizeSelect) {
      sizeSelect.value = String(state.pageSize);
    }

    if (totalRecords === 0) {
      status.textContent = "No matching records";
      prevButton.disabled = true;
      nextButton.disabled = true;
      return;
    }

    status.textContent =
      "Showing " +
      (start + 1) +
      "-" +
      Math.min(end, totalRecords) +
      " of " +
      totalRecords +
      " (Page " +
      state.page +
      " of " +
      totalPages +
      ")";

    prevButton.disabled = state.page <= 1;
    nextButton.disabled = state.page >= totalPages;
  }

  function getOrCreatePager(table, tableId) {
    var pager = document.querySelector(".table-pagination[data-table-id='" + tableId + "']");

    if (!pager) {
      pager = document.createElement("div");
      pager.className = "table-pagination";
      pager.setAttribute("data-table-id", tableId);
      table.insertAdjacentElement("afterend", pager);
    }

    if (pager.getAttribute("data-initialized") === "1") {
      return pager;
    }

    pager.innerHTML =
      "<div class='pagination-left'>" +
      "  <span class='pagination-label'>Rows per page</span>" +
      "  <select class='pagination-size-select' aria-label='Rows per page'>" +
      "    <option value='5'>5</option>" +
      "    <option value='10'>10</option>" +
      "  </select>" +
      "</div>" +
      "<div class='pagination-right'>" +
      "  <button type='button' class='pagination-btn' data-action='prev'>Previous</button>" +
      "  <span class='pagination-status'>Showing 0-0 of 0</span>" +
      "  <button type='button' class='pagination-btn' data-action='next'>Next</button>" +
      "</div>";

    var state = initializeTableState(tableId);
    var sizeSelect = pager.querySelector(".pagination-size-select");
    var prevButton = pager.querySelector(".pagination-btn[data-action='prev']");
    var nextButton = pager.querySelector(".pagination-btn[data-action='next']");

    sizeSelect.value = String(state.pageSize);

    sizeSelect.addEventListener("change", function () {
      var parsed = parseInt(sizeSelect.value, 10);
      state.pageSize = parsed === 10 ? 10 : 5;
      state.page = 1;
      applyFiltersAndPagination();
    });

    prevButton.addEventListener("click", function () {
      state.page = Math.max(1, state.page - 1);
      applyFiltersAndPagination();
    });

    nextButton.addEventListener("click", function () {
      state.page += 1;
      applyFiltersAndPagination();
    });

    pager.setAttribute("data-initialized", "1");
    return pager;
  }

  function applyFiltersAndPagination() {
    var filterState = getFilterState();
    var tables = document.querySelectorAll("table.paginated-table");

    tables.forEach(function (table, index) {
      var tableId = getTableId(table, index);
      table.setAttribute("data-table-id", tableId);

      var state = initializeTableState(tableId);
      var pager = getOrCreatePager(table, tableId);
      var dataRows = Array.prototype.slice.call(
        table.querySelectorAll("tbody tr[data-customer-id]")
      );

      if (dataRows.length === 0) {
        pager.classList.add("hidden-row");
        return;
      }

      pager.classList.remove("hidden-row");

      var matchedRows = dataRows.filter(function (row) {
        return rowMatchesFilter(row, filterState);
      });

      var totalRecords = matchedRows.length;
      var totalPages = Math.max(1, Math.ceil(totalRecords / state.pageSize));

      if (state.page > totalPages) {
        state.page = totalPages;
      }
      if (state.page < 1) {
        state.page = 1;
      }

      var start = (state.page - 1) * state.pageSize;
      var end = start + state.pageSize;

      dataRows.forEach(function (row) {
        row.classList.add("hidden-row");
      });

      matchedRows.forEach(function (row, matchIndex) {
        if (matchIndex >= start && matchIndex < end) {
          row.classList.remove("hidden-row");
        }
      });

      updatePaginationStatus(pager, state, totalRecords, start, end, totalPages);
    });
  }

  function resetPagesToFirst() {
    Object.keys(tableState).forEach(function (tableId) {
      tableState[tableId].page = 1;
    });
  }

  function bindRunSelectorShortcut() {
    var runIdSelect = document.getElementById("run_id");
    if (!runIdSelect) {
      return;
    }

    runIdSelect.addEventListener("change", function () {
      var form = runIdSelect.closest("form");
      if (form) {
        form.submit();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    var searchInput = document.getElementById("customerSearch");
    var decisionFilter = document.getElementById("decisionFilter");

    if (searchInput) {
      searchInput.addEventListener("input", function () {
        resetPagesToFirst();
        applyFiltersAndPagination();
      });
    }

    if (decisionFilter) {
      decisionFilter.addEventListener("change", function () {
        resetPagesToFirst();
        applyFiltersAndPagination();
      });
    }

    bindRunSelectorShortcut();
    applyFiltersAndPagination();
  });
})();
