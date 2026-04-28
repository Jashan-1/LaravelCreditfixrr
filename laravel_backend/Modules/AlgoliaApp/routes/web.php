<?php

use Illuminate\Support\Facades\Route;
use Modules\AlgoliaApp\Http\Controllers\AlgoliaAppController;

Route::middleware(['auth', 'verified'])->group(function () {
    Route::resource('algoliaapps', AlgoliaAppController::class)->names('algoliaapp');
});
